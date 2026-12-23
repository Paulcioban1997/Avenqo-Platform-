// Test-only API fixtures for Enterprise Intelligence visual validation.
// Every figure below is a clearly identified FIXTURE served to the browser by Playwright routes;
// none of it ships in the application bundle. The company is called "Atelier Fixture (test data)".
import { chromium } from "playwright";

export const COMPANY_ID = "c0000000-0000-4000-8000-000000000001";
export const USER_ID = "u0000000-0000-4000-8000-000000000001";

export const THEMES = {
  cosmic: { primary_color: "#0076FF", secondary_color: "#060B13", accent_color: "#00D4FF" },
  aurora_light: { primary_color: "#3B82F6", secondary_color: "#F8FAFC", accent_color: "#8B5CF6" },
  midnight_gold: { primary_color: "#D4AF37", secondary_color: "#0B0B14", accent_color: "#F5D76E" },
};

const json = (body, status = 200) => ({ status, contentType: "application/json", body: JSON.stringify(body) });

export function fakeJwt() {
  const encode = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
  return `${encode({ alg: "none", typ: "JWT" })}.${encode({ sub: USER_ID, exp: Math.floor(Date.now() / 1000) + 86400 })}.fixture`;
}

const WEEKLY_HISTORY = [38200, 40150, 39400, 42800, 44100, 43650, 46200, 47900, 47100, 49800, 51250, 50600];

function forecastFor(period) {
  const horizon = period === "last_7_days" ? 4 : period === "last_90_days" ? 12 : 8;
  const points = Array.from({ length: horizon }, (_, i) => {
    const value = 52000 + i * 1450 + (i % 2) * 600;
    return { period: String(i + 1), value, orders_volume: Math.round(value / 78), lower_bound: Math.round(value * 0.9), upper_bound: Math.round(value * 1.1) };
  });
  return { granularity: "week", method: "holt_winters_additive", horizon, forecasted_total: points.reduce((s, p) => s + p.value, 0), forecasted_orders: points.reduce((s, p) => s + p.orders_volume, 0), historical_context: null, points };
}

export function makeApi({ scenario = "full", theme = "cosmic", locale = "fr" } = {}) {
  const empty = scenario === "empty";
  const denied = scenario === "denied";
  return function apiResponse(path, url) {
    if (path === "/api/v1/auth/me") {
      return json({
        user: { id: USER_ID, first_name: "Alex", last_name: "Fixture", role: "owner", permissions: ["data:read", "data:write", "data:manage", "retail:read", "ai:use", "company:manage", "billing:manage", "modules:manage"], is_platform_admin: false, job_title: "Owner" },
        company: { id: COMPANY_ID, name: "Atelier Fixture (test data)", subscription_plan: "professional", preferred_language: locale, display_currency: "CAD", industry: "retail" },
        organizations: [{ id: COMPANY_ID, name: "Atelier Fixture (test data)", slug: "atelier-fixture", subscription_plan: "professional", role: "owner", is_current: true }],
      });
    }
    if (path === "/api/v1/modules/entitlements") return json({ active_modules: ["retail", "accounting", "hr", "crm"] });
    if (path === "/api/v1/onboarding/branding") return json(THEMES[theme] ?? THEMES.cosmic);
    if (path === "/api/v1/onboarding/workspace-access") return json({ workspace_open: true });
    if (path === "/api/v1/billing/ai-credits") return json({ remaining: 5320, limit: 20000, used: 14680 });
    if (path.startsWith("/api/v1/datasets/sources") || path.startsWith("/api/v1/retail/sources")) return json([]);
    if (path === "/api/v1/workspace/sources/selection") return json({ selected_source_ids: [], sources: [] });
    if (path === "/api/v1/theme-preferences") return json({ theme_id: null, favorite_theme_ids: [], has_explicit_theme: false });
    if (path === "/api/v1/ai/chat/conversations" && url.searchParams.size === 0) return json({ id: "conv-fixture", title: "fixture" });
    if (path === "/api/v1/ai/chat/conversations") return json([]);
    if (path.startsWith("/api/v1/ai/central/conversations/")) {
      return json({ status: "success", answer: "Fixture assistant reply: analysis available once real data is connected.", grounded_source: null, tool_outcomes: [] });
    }
    if (path === "/api/v1/live/stream") return null;
    if (denied && ["/api/v1/recommendations", "/api/v1/retail/inventory", "/api/v1/sales/summary"].includes(path)) return json({ detail: "forbidden" }, 403);

    if (path === "/api/v1/sales/summary") {
      const period = url.searchParams.get("period") ?? "last_30_days";
      if (empty) {
        return json({ status: "INSUFFICIENT_DATA", available: false, currency: "CAD", capabilities: [], summary: null, trend: { granularity: "week", points: [] }, forecast: null, forecast_unavailable_reason: "insufficient_weekly_history", period: { key: period }, data_freshness: {}, source_context: {} });
      }
      return json({
        status: "READY", available: true, currency: "CAD", capabilities: ["forecast"], period: { key: period },
        summary: { revenue: 51250, orders: 658, average_order_value: 77.9, rows_considered: 658, previous_revenue: 47900, previous_orders: 612, revenue_change_percent: 7.0, orders_change_percent: 7.5 },
        trend: { granularity: "week", points: WEEKLY_HISTORY.map((revenue, i) => ({ period: new Date(Date.UTC(2026, 3, 6) + i * 7 * 86400000).toISOString().slice(0, 10), revenue, orders: Math.round(revenue / 78), change_percent: null })) },
        forecast: forecastFor(period), forecast_unavailable_reason: null,
        data_freshness: { freshness_status: "FRESH", last_updated_at: new Date().toISOString() }, source_context: { state: "READY", name: "Boutique Fixture" },
      });
    }
    if (path === "/api/v1/retail/inventory") {
      if (empty) return json({ inventory: [], total: 0, anomalies: [], anomaly_state: "insufficient_data", anomaly_sample_size: 0, source: {}, data_freshness: null });
      const src = { selection: "dataset", provider: "csv", name: "Boutique Fixture" };
      return json({
        inventory: [], total: 120, anomaly_state: "detected", anomaly_sample_size: 120, source: src, data_freshness: null,
        anomalies: [
          { id: "sales-drop:p1", type: "sales_drop", product: "Fixture Product A", sku: "FX-001", metric: "product_revenue", period: "last_30_days_vs_previous", expected_value: 4200, expected_range: { lower: 2100, upper: null }, observed_value: 0, delta: -4200, severity: "critical", source: src, detected_at: new Date().toISOString(), explanation: "product_sales_dropped_to_zero" },
          { id: "stock-low:p2", type: "inventory_outlier", product: "Fixture Product B", sku: "FX-002", metric: "stock_quantity", period: "current", expected_value: 48, expected_range: { lower: 12, upper: 140 }, observed_value: 3, delta: -45, severity: "medium", source: src, detected_at: new Date().toISOString(), explanation: "stock_outside_expected_range" },
        ],
      });
    }
    if (path === "/api/v1/recommendations") {
      if (empty) return json({ status: "READY", currency: "CAD", generated_at: new Date().toISOString(), recommendation_state: "INSUFFICIENT_DATA", data_freshness: {}, recommendations: [] });
      const base = { explanation: "", priority: "medium", severity_reason: "", severity_score: null, severity_factors: {}, source_capability: "sales", period: "last_30_days", source: { selection: "dataset", provider: "csv", name: "Boutique Fixture" }, freshness_status: "FRESH", freshness_timestamp: null, affected_entity: null, confidence: 0.82, affected_product: null, recommended_action: "", generated_at: new Date().toISOString(), source_model_version: "fixture", lifecycle: "open" };
      return json({
        status: "READY", currency: "CAD", generated_at: new Date().toISOString(), recommendation_state: "READY", data_freshness: {},
        recommendations: [
          { ...base, id: "r1", type: "revenue_decline", severity: "high", priority: "high", title: "Revenue decline", description: "", metric: "revenue", evidence: { current: 18400, previous: 21200, change_percent: -13.2 }, suggested_action: "", estimated_impact: 2800, action_route: "/retail/sales" },
          { ...base, id: "r2", type: "product_growth", severity: "medium", priority: "medium", title: "Product growth", description: "", metric: "product_revenue", evidence: { current: 5120, previous: 3900, change_percent: 31.3 }, affected_product: { name: "Fixture Product C" }, suggested_action: "", estimated_impact: 1220, action_route: "/retail/products" },
          { ...base, id: "r3", type: "product_concentration", severity: "low", priority: "low", title: "Product concentration", description: "", metric: "revenue_share", evidence: { current: 61 }, affected_product: { name: "Fixture Product A" }, suggested_action: "", estimated_impact: null, action_route: "/retail/products" },
          { ...base, id: "r4", type: "product_decline", severity: "low", priority: "low", title: "Product decline", description: "", metric: "product_revenue", evidence: { current: 900, previous: 1300, change_percent: -30.8 }, affected_product: { name: "Fixture Product D" }, suggested_action: "", estimated_impact: 400, action_route: "/retail/products" },
        ],
      });
    }
    if (path === "/api/v1/company/sector-profile") {
      return json({
        primary: { code: "retail", engine_sector: "retail", label: "Commerce de détail", label_fr: "Commerce de détail", label_en: "Retail", declared_source: "settings", custom_name: null, is_primary: true },
        secondary: [{ code: "ecommerce", engine_sector: "ecommerce", label: "Commerce en ligne", label_fr: "Commerce en ligne", label_en: "E-commerce", declared_source: "settings", custom_name: null, is_primary: false }],
        suggestions: empty ? [] : [{ id: "sg-1", code: "wholesale", engine_sector: "wholesale", label: "Vente en gros", label_fr: "Vente en gros", label_en: "Wholesale", confidence: 0.74, sources: [{ name: "Boutique Fixture", confidence: 0.74 }] }],
        recommended_modules: ["retail", "crm", "accounting"],
        suggested_kpis: [
          { key: "live_revenue", label_fr: "Ventes en direct", label_en: "Live sales", unit: "currency", sector_code: "retail" },
          { key: "orders", label_fr: "Commandes", label_en: "Orders", unit: "count", sector_code: "retail" },
          { key: "stock_alerts", label_fr: "Alertes de stock", label_en: "Stock alerts", unit: "count", sector_code: "retail" },
        ],
        needs_confirmation: false, max_secondary_sectors: 4, can_edit: true,
      });
    }
    if (path === "/api/v1/dashboard") {
      const kpi = (key, value, previous) => ({ key, value, previous_value: previous, change_percent: previous ? ((value - previous) / previous) * 100 : null, currency: "CAD", available: true });
      return json({ company: { currency: "CAD" }, sector: { retail_metrics: true }, kpis: [kpi("revenue", 48210.5, 45120), kpi("orders", 612, 590), kpi("average_order_value", 78.77, 76.47), kpi("customers", 418, 402)], priorities: [], trend: { points: [] }, data_date_span: {} });
    }
    if (path === "/api/v1/live/dashboard") {
      const sector = { sector_code: "retail", name_fr: "Commerce de détail", name_en: "Retail", is_primary: true };
      return json({
        company_id: COMPANY_ID, actor_user_id: USER_ID, company_name: "Atelier Fixture (test data)", currency: "CAD", window_days: 1, latest_seq_id: 0, live_status: empty ? "no_live_source" : "live", is_live: !empty,
        freshness_label_fr: "Aucune source en temps réel", freshness_label_en: "No real-time source", active_sectors: [sector], primary_sector: sector, kpis: [],
        financial_lifecycle: { operations_count: 0, sales_recorded: 0, invoices_issued: 0, payment_authorized: 0, payment_received: 0, confirmed_bank_settlement: 0, refunds: 0, expenses: 0 },
        series: [], hourly_activity: [], recent_events: [], sources: [], establishments: [],
        triggered_alerts: empty ? [] : [{ id: "al-1", name: "Fixture alert rule", metric_key: "live_revenue", current_value: 120, threshold: 200, severity: "warning", kind: "rule" }],
        open_dead_letters_count: 0, metrics: { avg_ingestion_latency_ms: 0, duplicates_prevented: 0, active_sse_connections: 0 },
      });
    }
    if (path === "/api/v1/live/sectors") return json([]);
    if (path === "/api/v1/crm/global-intelligence/markers") return json({ scope: "tenant_company_sites", generated_at: new Date().toISOString(), workspace: {}, markers: [] });
    if (path === "/api/v1/global-intelligence/snapshot") return json({ scope: "tenant_authorized_geography", generated_at: new Date().toISOString(), workspace: {}, markers: [], layers: ["sites"], unavailable_layers: {}, view: { scale: "world" }, kpis: { marker_count: 0, site_count: 0, client_count: 0, prospect_count: 0, appointment_count: 0, countries: 0 } });
    return json({ detail: "fixture_not_found" }, 404);
  };
}

export async function newFixtureContext(browser, baseUrl, { width, height, locale = "fr", theme = "cosmic", mode = "dark", scenario = "full", video = null, dpr = 1 }) {
  const context = await browser.newContext({
    viewport: { width, height }, deviceScaleFactor: dpr, hasTouch: width < 1024,
    ...(video ? { recordVideo: { dir: video, size: { width, height } } } : {}),
  });
  await context.addCookies([{ name: "avenqo_access_token", value: fakeJwt(), url: baseUrl }, { name: "avenqo-locale", value: locale, url: baseUrl }]);
  await context.addInitScript(([loc, themeMode]) => {
    window.localStorage.setItem("avenqo-locale", loc);
    window.localStorage.setItem("avenqo_theme_mode", themeMode);
    window.sessionStorage.setItem("avenqo-locale-explicit", "1");
  }, [locale, mode]);
  const api = makeApi({ scenario, theme, locale });
  await context.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const response = api(url.pathname, url);
    if (response === null) return route.abort();
    return route.fulfill(response);
  });
  await context.route("**/api/auth/**", (route) => route.fulfill(json({ ok: true })));
  return context;
}

export async function launch() {
  return chromium.launch({ headless: true });
}
