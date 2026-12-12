// Visual check of the PMC Super Admin "Mission Control" against a mocked API.
// Usage: BASE_URL=http://localhost:3100 OUT_DIR=/tmp/shots LABEL=after node scripts/capture-pmc-mission-control.mjs
// Every /api/v1 request is answered locally from scripts/pmc-fixture.mjs: no backend is contacted
// and every figure on the screenshots is a labelled test fixture, never Sandbox or production data.
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { adminIdentity, buildOverview, catalog, metricsAvailability, metricsIncidents, metricsMrrHistory, metricsStats, notifications } from "./pmc-fixture.mjs";

const BASE_URL = process.env.BASE_URL || "http://localhost:3100";
const OUT_DIR = process.env.OUT_DIR || resolve("capture-pmc");
const LABEL = process.env.LABEL || "after";
const ONLY = process.env.ONLY ? process.env.ONLY.split(",") : null;
const EMPTY = process.env.EMPTY === "1";
mkdirSync(OUT_DIR, { recursive: true });

const json = (body, status = 200) => ({ status, contentType: "application/json", body: JSON.stringify(body) });
const fakeJwt = () => {
  const encode = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
  return `${encode({ alg: "none", typ: "JWT" })}.${encode({ sub: adminIdentity.user.id, exp: Math.floor(Date.now() / 1000) + 86400 })}.fixture`;
};

function emptyOverview() {
  const overview = buildOverview();
  const empty = { ...overview, companies: [], companies_count: 0, scoped_companies_count: 0, active_subscriptions: 0, active_trials: 0, plans: {}, commercial_plans: {}, ai_credits_used: null, ai_credits_status: "unavailable", mrr: [], arr: [] };
  empty.company_classifications = { commercial: 0, test: 0, demo: 0, to_verify: 0 };
  for (const key of ["commercial", "test", "consolidated"]) {
    const view = empty.statistics.views[key];
    view.monthly = []; view.plans = {}; view.companies = { total: 0, by_classification: {} };
    view.money = { revenue_commercial_live: [], revenue_subscriptions: [], revenue_credit_packs: [], credit_pack_refunds: [], cashed_live_non_commercial: [], stripe_test_mode: [], unknown_mode: [] };
    view.ai_credits = { ...view.ai_credits, status: "unavailable", used: null, included_allowance_observed: null, utilization_percent: null };
  }
  empty.statistics.recurring = { status: "zero", basis: "latest_live_paid_invoice_net_of_tax", mrr: [], arr: [], subscriptions_counted: 0, excluded: {} };
  return empty;
}

function api(path, url) {
  if (path === "/api/v1/auth/me") return json(adminIdentity);
  if (path === "/api/v1/platform/overview") return json(EMPTY ? emptyOverview() : buildOverview());
  if (path === "/api/v1/platform/notifications") return json(EMPTY ? { scope: "platform_metadata_only", notifications: [] } : notifications);
  if (path === "/api/v1/platform/catalog") return json(catalog);
  if (path === "/api/v1/platform/metrics/mrr-history") return json(metricsMrrHistory({ empty: EMPTY }));
  if (path === "/api/v1/platform/metrics/availability") return json(metricsAvailability({ empty: EMPTY }));
  if (path === "/api/v1/platform/metrics/incidents") return json(metricsIncidents({ empty: EMPTY }));
  if (path === "/api/v1/platform/metrics/stats") return json(metricsStats(url.searchParams.get("view") || "commercial", { empty: EMPTY }));
  if (path === "/api/v1/theme-preferences") return json({ favorites: [], active_theme_id: null });
  if (path === "/api/v1/billing/ai-credits") return json({ remaining: 0, limit: 0, used: 0 });
  return json({ detail: `fixture: unmocked ${path}` }, 404);
}

const VIEWPORTS = {
  "desktop-1440x810": { width: 1440, height: 810 },
  "desktop-1024x576": { width: 1024, height: 576 },
  "tablet-768x1024": { width: 768, height: 1024 },
  "mobile-390x844": { width: 390, height: 844 },
};

const browser = await chromium.launch();
for (const [name, viewport] of Object.entries(VIEWPORTS)) {
  for (const scheme of ["dark", "light"]) {
    const shotName = `${LABEL}-${name}-${scheme}${EMPTY ? "-empty" : ""}`;
    if (ONLY && !ONLY.some((token) => shotName.includes(token))) continue;
    const context = await browser.newContext({ viewport, colorScheme: scheme, deviceScaleFactor: 1 });
    await context.addCookies([{ name: "avenqo_access_token", value: fakeJwt(), url: BASE_URL }]);
    await context.addInitScript((mode) => {
      window.localStorage.setItem("avenqo_theme_mode", mode);
      window.localStorage.setItem("avenqo-locale", "fr");
    }, scheme);
    await context.route("**/api/v1/**", (route) => {
      const url = new URL(route.request().url());
      return route.fulfill(api(url.pathname, url));
    });
    const page = await context.newPage();
    await page.goto(`${BASE_URL}/dashboard`, { waitUntil: "networkidle" });
    await page.waitForTimeout(2500);
    await page.screenshot({ path: resolve(OUT_DIR, `${shotName}.png`), fullPage: false });
    if (viewport.width >= 1024) await page.screenshot({ path: resolve(OUT_DIR, `${shotName}-full.png`), fullPage: true });
    await context.close();
    console.log("captured", shotName);
  }
}
await browser.close();
