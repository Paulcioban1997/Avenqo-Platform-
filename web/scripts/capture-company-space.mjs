// Responsive check of the company space against a mocked API.
// Usage: BASE_URL=http://localhost:3100 OUT_DIR=/tmp/shots [VIDEO_DIR=/tmp/video] node scripts/capture-company-space.mjs
// Every /api/v1 request is answered locally; no backend is contacted.
import { chromium } from "playwright";
import { mkdirSync } from "fs";
import { resolve } from "path";

const BASE_URL = process.env.BASE_URL || "http://localhost:3100";
const OUT_DIR = process.env.OUT_DIR || resolve("capture-company-space");
const VIDEO_DIR = process.env.VIDEO_DIR || "";
mkdirSync(OUT_DIR, { recursive: true });

const COMPANY_ID = "c0000000-0000-4000-8000-000000000001";
const USER_ID = "u0000000-0000-4000-8000-000000000001";
const THEMES = {
  avenqo_obsidian: { primary_color: "#0076FF", secondary_color: "#0B132B", accent_color: "#00D4FF" },
  aurora_light: { primary_color: "#3B82F6", secondary_color: "#F8FAFC", accent_color: "#8B5CF6" },
};

function fakeJwt() {
  const encode = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
  return `${encode({ alg: "none", typ: "JWT" })}.${encode({ sub: USER_ID, exp: Math.floor(Date.now() / 1000) + 86400 })}.fixture`;
}

const json = (body, status = 200) => ({ status, contentType: "application/json", body: JSON.stringify(body) });

function apiResponse(path, theme) {
  if (path === "/api/v1/auth/me") {
    return json({
      user: { id: USER_ID, first_name: "Dana", last_name: "Owner", role: "owner", permissions: ["data:read", "data:write"], is_platform_admin: false },
      company: { id: COMPANY_ID, name: "Atelier Fixture", subscription_plan: "professional", preferred_language: "fr", display_currency: "CAD", industry: "retail" },
      organizations: [{ id: COMPANY_ID, name: "Atelier Fixture", slug: "atelier-fixture", subscription_plan: "professional", role: "owner", is_current: true }],
    });
  }
  if (path === "/api/v1/modules/entitlements") return json({ active_modules: ["retail", "accounting", "hr", "crm"] });
  if (path === "/api/v1/onboarding/branding") return json(THEMES[theme]);
  if (path === "/api/v1/onboarding/workspace-access") return json({ workspace_open: true });
  if (path === "/api/v1/billing/ai-credits") return json({ remaining: 6200, limit: 20000, used: 13800 });
  if (path.startsWith("/api/v1/datasets/sources") || path.startsWith("/api/v1/retail/sources")) return json([]);
  if (path === "/api/v1/workspace/sources/selection") return json({ selected_source_ids: [], sources: [] });
  if (path === "/api/v1/global-intelligence/snapshot" || path === "/api/v1/crm/global-intelligence/markers") {
    return json({
      scope: "tenant_company_sites",
      generated_at: new Date().toISOString(),
      workspace: { industry: "Retail", timezone: "America/Toronto", city: "Montréal", country: "Canada" },
      markers: [{ id: COMPANY_ID, name: "Atelier Fixture", city: "Montréal", country: "Canada", timezone: "America/Toronto", latitude: 45.5017, longitude: -73.5673 }],
    });
  }
  if (path === "/api/v1/dashboard") {
    const kpi = (key, value, previous) => ({ key, value, previous_value: previous, change_percent: previous ? ((value - previous) / previous) * 100 : null, currency: "CAD", available: true });
    return json({
      company: { currency: "CAD" },
      sector: { retail_metrics: true },
      kpis: [kpi("revenue", 48210.5, 45120), kpi("orders", 612, 590), kpi("average_order_value", 78.77, 76.47), kpi("customers", 418, 402)],
      priorities: [],
      trend: { points: [] },
      data_date_span: {},
    });
  }
  if (path === "/api/v1/live/dashboard") {
    const sector = { sector_code: "retail", name_fr: "Commerce de détail", name_en: "Retail", is_primary: true };
    return json({
      company_id: COMPANY_ID, actor_user_id: USER_ID, company_name: "Atelier Fixture", currency: "CAD", window_days: 1,
      latest_seq_id: 0, live_status: "no_live_source", is_live: false,
      freshness_label_fr: "Aucune source en temps réel", freshness_label_en: "No real-time source",
      active_sectors: [sector], primary_sector: sector, kpis: [],
      financial_lifecycle: { operations_count: 0, sales_recorded: 0, invoices_issued: 0, payment_authorized: 0, payment_received: 0, confirmed_bank_settlement: 0, refunds: 0, expenses: 0 },
      series: [], hourly_activity: [], recent_events: [], sources: [], establishments: [], triggered_alerts: [],
      open_dead_letters_count: 0, metrics: { avg_ingestion_latency_ms: 0, duplicates_prevented: 0, active_sse_connections: 0 },
    });
  }
  if (path === "/api/v1/live/sectors") return json([]);
  if (path === "/api/v1/ai/chat/conversations") return json([]);
  return json({ detail: "fixture_not_found" }, 404);
}

async function newContext(browser, { width, height, locale = "fr", theme = "avenqo_obsidian", mode = "dark", video = false }) {
  const context = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor: width < 600 ? 2 : 1,
    hasTouch: width < 1024,
    ...(video && VIDEO_DIR ? { recordVideo: { dir: VIDEO_DIR, size: { width, height } } } : {}),
  });
  await context.addCookies([{ name: "avenqo_access_token", value: fakeJwt(), url: BASE_URL }, { name: "avenqo-locale", value: locale, url: BASE_URL }]);
  await context.addInitScript(([loc, themeMode]) => {
    window.localStorage.setItem("avenqo-locale", loc);
    window.localStorage.setItem("avenqo_theme_mode", themeMode);
    window.sessionStorage.setItem("avenqo-locale-explicit", "1");
  }, [locale, mode]);
  await context.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/v1/live/stream") return route.abort();
    return route.fulfill(apiResponse(url.pathname, theme));
  });
  await context.route("**/api/auth/**", (route) => route.fulfill(json({ ok: true })));
  return context;
}

async function overflowReport(page) {
  return page.evaluate(() => {
    const width = document.documentElement.clientWidth;
    const offenders = [];
    for (const element of document.querySelectorAll("body *")) {
      const rect = element.getBoundingClientRect();
      if (rect.width === 0 || getComputedStyle(element).position === "fixed") continue;
      if (rect.right > width + 1 && !element.closest("[data-allow-overflow], .overflow-x-auto, canvas")) {
        offenders.push(`${element.tagName.toLowerCase()}.${String(element.className).slice(0, 60)}`);
      }
      if (offenders.length >= 5) break;
    }
    return { scrollWidth: document.documentElement.scrollWidth, width, offenders };
  });
}

async function truncatedBottomLabels(page) {
  return page.evaluate(() => {
    const nav = document.querySelector('[data-testid="mobile-bottom-nav"]');
    if (!nav || getComputedStyle(nav).display === "none") return [];
    return [...nav.querySelectorAll("span")]
      .filter((span) => span.textContent?.trim() && (span.scrollWidth > span.clientWidth + 1 || span.textContent.includes("…")))
      .map((span) => span.textContent.trim());
  });
}

async function settle(page) {
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.waitForResponse((response) => response.url().endsWith("/earth/natural-earth-day.jpg"), { timeout: 1 }).catch(() => {});
  await page.waitForTimeout(2500);
}

const failures = [];
const saved = [];

async function shot(page, name) {
  const path = resolve(OUT_DIR, `${name}.png`);
  await page.screenshot({ path, fullPage: false });
  saved.push(path);
  const report = await overflowReport(page);
  if (report.scrollWidth > report.width + 1) failures.push(`${name}: horizontal overflow ${report.scrollWidth}>${report.width} ${report.offenders.join(", ")}`);
  const cut = await truncatedBottomLabels(page);
  if (cut.length) failures.push(`${name}: truncated bottom nav labels ${cut.join(" | ")}`);
}

async function captureModes(browser, label, viewport, extra = {}) {
  const context = await newContext(browser, { ...viewport, ...extra });
  const page = await context.newPage();
  for (const mode of ["global", "live", "history"]) {
    await page.goto(`${BASE_URL}/dashboard?mode=${mode}`);
    await settle(page);
    const selected = await page.locator(`[data-testid="data-mode-bar"] [role="tab"][aria-selected="true"]`).getAttribute("data-mode").catch(() => null);
    if (selected !== mode) failures.push(`${label} ${mode}: selected tab is ${selected}`);
    const lang = await page.evaluate(() => [document.documentElement.lang, document.documentElement.dir]);
    const expected = extra.locale || "fr";
    if (!lang[0].startsWith(expected)) failures.push(`${label} ${mode}: html lang ${lang[0]}`);
    if (["ar", "he", "fa", "ur"].includes(expected) !== (lang[1] === "rtl")) failures.push(`${label} ${mode}: dir ${lang[1]}`);
    await shot(page, `${label}-${mode}`);
  }
  await context.close();
}

const browser = await chromium.launch({ headless: true });
try {
  await captureModes(browser, "desktop-1440-fr", { width: 1440, height: 900 });
  await captureModes(browser, "tablet-820-fr", { width: 820, height: 1180 });
  await captureModes(browser, "mobile-390-fr", { width: 390, height: 844 });
  await captureModes(browser, "mobile-360-en", { width: 360, height: 740 }, { locale: "en" });
  await captureModes(browser, "mobile-390-ar-rtl", { width: 390, height: 844 }, { locale: "ar" });
  await captureModes(browser, "tablet-820-de", { width: 820, height: 1180 }, { locale: "de" });
  await captureModes(browser, "desktop-1280-en-aurora-light", { width: 1280, height: 800 }, { locale: "en", theme: "aurora_light", mode: "light" });

  for (const [label, viewport] of [["desktop-1440-fr", { width: 1440, height: 900 }], ["mobile-390-fr", { width: 390, height: 844 }]]) {
    const context = await newContext(browser, viewport);
    const page = await context.newPage();
    await page.goto(`${BASE_URL}/accounting?mode=live`);
    await settle(page);
    await shot(page, `${label}-accounting-live`);
    if (viewport.width < 1024) {
      await page.goto(`${BASE_URL}/dashboard?mode=global`);
      await settle(page);
      await page.locator('[aria-controls="app-sidebar"]').first().click();
      await page.waitForTimeout(500);
      await shot(page, `${label}-menu-open`);
    } else {
      await page.goto(`${BASE_URL}/dashboard?mode=global`);
      await settle(page);
      await page.locator('[data-testid="app-sidebar"]').screenshot({ path: resolve(OUT_DIR, `${label}-sidebar.png`) });
      saved.push(resolve(OUT_DIR, `${label}-sidebar.png`));
    }
    const hrLinks = await page.locator('[data-testid="app-sidebar"] a[href="/hr"]').count();
    if (hrLinks !== 1) failures.push(`${label}: expected one HR link, found ${hrLinks}`);
    await context.close();
  }

  if (VIDEO_DIR) {
    const context = await newContext(browser, { width: 390, height: 844, video: true });
    const page = await context.newPage();
    await page.addInitScript(() => {
      window.addEventListener("DOMContentLoaded", () => {
        const dot = document.createElement("div");
        dot.style.cssText = "position:fixed;z-index:2147483647;width:18px;height:18px;border-radius:50%;background:rgba(255,64,129,.75);border:2px solid #fff;pointer-events:none;transform:translate(-50%,-50%);left:-20px;top:-20px;transition:left .08s,top .08s";
        document.body.appendChild(dot);
        document.addEventListener("mousemove", (event) => { dot.style.left = `${event.clientX}px`; dot.style.top = `${event.clientY}px`; }, true);
      });
    });
    await page.goto(`${BASE_URL}/dashboard?mode=global`);
    await settle(page);
    for (const selector of [
      '[data-testid="data-mode-bar"] [data-mode="live"]',
      '[data-testid="data-mode-bar"] [data-mode="history"]',
      '[data-testid="data-mode-bar"] [data-mode="global"]',
    ]) {
      const target = page.locator(selector);
      await target.hover();
      await page.waitForTimeout(400);
      await target.click();
      await settle(page);
    }
    const openHistory = page.getByRole("button", { name: /historiques/i }).last();
    if (await openHistory.count()) {
      await openHistory.scrollIntoViewIfNeeded();
      await openHistory.hover();
      await page.waitForTimeout(400);
      await openHistory.click();
      await settle(page);
    }
    await page.mouse.wheel(0, 900);
    await page.waitForTimeout(800);
    const menu = page.locator('[aria-controls="app-sidebar"]').first();
    await menu.hover();
    await menu.click();
    await page.waitForTimeout(1200);
    console.log(`VIDEO ${await page.video().path()}`);
    await context.close();
  }
} finally {
  await browser.close();
}

for (const path of saved) console.log(`SAVED ${path}`);
if (failures.length) {
  console.error(failures.join("\n"));
  process.exit(1);
}
console.log("OK no horizontal overflow, no truncated bottom labels, single HR entry, modes selected");
