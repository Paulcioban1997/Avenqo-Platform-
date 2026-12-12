// End-to-end audit of the 30 premium themes against a running Avenqo web app + API.
//
// For every theme, on desktop / tablet / phone and for both surfaces (company space and
// Super Admin), it: selects the theme through the real catalog UI (hover preview, click),
// checks the immediate application, the PUT/GET /api/v1/theme-preferences persistence and a
// reload, runs a computed-style WCAG contrast audit on charts / tables / menus / dialogs /
// forms, checks horizontal overflow, and writes real screenshots.
//
// Usage:
//   BASE_URL=http://localhost:3100 COMPANY_TOKEN=... ADMIN_TOKEN=... OUT_DIR=/tmp/themes \
//   [SURFACE=company|admin] [THEMES=id1,id2] [VIEWPORTS=desktop,tablet,phone] \
//   node scripts/audit-premium-themes.mjs
//
// Tokens are sandbox/test credentials of a local harness; never pass production secrets.
import { chromium } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const BASE_URL = process.env.BASE_URL || "http://localhost:3100";
const OUT_DIR = resolve(process.env.OUT_DIR || "theme-audit");
const SURFACE = process.env.SURFACE || "company";
const TOKEN = SURFACE === "admin" ? process.env.ADMIN_TOKEN : process.env.COMPANY_TOKEN;
const ONLY_THEMES = (process.env.THEMES || "").split(",").filter(Boolean);
const VIEWPORT_NAMES = (process.env.VIEWPORTS || "desktop,tablet,phone").split(",");
const SHOT_EXT = process.env.SHOT_EXT || "png";
if (!TOKEN) throw new Error("Missing token for surface " + SURFACE);

const VIEWPORTS = {
  desktop: { width: 1440, height: 900, deviceScaleFactor: 1, hasTouch: false, isMobile: false },
  tablet: { width: 834, height: 1112, deviceScaleFactor: 1, hasTouch: true, isMobile: true },
  phone: { width: 390, height: 844, deviceScaleFactor: 2, hasTouch: true, isMobile: true },
};

const THEME_ID_RE = /id:\s*"([a-z0-9_]+)",\s*\n\s*number:\s*(\d+),\s*\n\s*name:\s*"([^"]+)"/g;
const { readFileSync } = await import("node:fs");
const catalogSource = readFileSync(resolve("src/lib/themes/theme-catalog.ts"), "utf8");
const CATALOG = [...catalogSource.matchAll(THEME_ID_RE)].map((m) => ({ id: m[1], number: Number(m[2]), name: m[3] }));
if (CATALOG.length !== 30) throw new Error(`Expected 30 themes in the web catalog, found ${CATALOG.length}`);
const THEMES = ONLY_THEMES.length ? CATALOG.filter((theme) => ONLY_THEMES.includes(theme.id)) : CATALOG;

const LIVE_FIXTURE = {
  company_id: "fixture", actor_user_id: "fixture", company_name: "Atelier Fixture", currency: "CAD", window_days: 30,
  latest_seq_id: 42, live_status: "live", is_live: true,
  freshness_label_fr: "Données en direct (fixture d'audit)", freshness_label_en: "Live data (audit fixture)",
  last_sync_at: new Date().toISOString(),
  active_sectors: [{ sector_code: "retail", name_fr: "Commerce de détail", name_en: "Retail", is_primary: true }],
  primary_sector: { sector_code: "retail", name_fr: "Commerce de détail", name_en: "Retail", default_event_types: ["SaleCreated"] },
  company_sector_profile: { primary: { code: "retail", label_fr: "Commerce", label_en: "Retail" }, secondary: [], recommended_modules: [], needs_confirmation: false },
  kpis: [
    { key: "sales", label_fr: "Ventes", label_en: "Sales", unit: "currency", value: 18240, previous_value: 15100, delta_percent: 20.8 },
    { key: "orders", label_fr: "Commandes", label_en: "Orders", unit: "count", value: 214, previous_value: 190, delta_percent: 12.6 },
  ],
  financial_lifecycle: { operations_count: 214, sales_recorded: 18240, invoices_issued: 15000, payment_authorized: 1000, payment_received: 12200, confirmed_bank_settlement: 9800, refunds: 120, expenses: 3100 },
  series: Array.from({ length: 12 }, (_, i) => ({ period: `2026-12-${String(i + 1).padStart(2, "0")}`, revenue: 900 + ((i * 377) % 1200), settled: 600 + ((i * 211) % 900), events: 8 + ((i * 7) % 19) })),
  hourly_activity: Array.from({ length: 12 }, (_, i) => ({ period: `2026-12-11T${String(i + 6).padStart(2, "0")}:00:00Z`, events: 3 + ((i * 5) % 17) })),
  comparisons: {
    hour: { events: 9, previous_events: 7, events_delta_percent: 28.5, revenue: 410, previous_revenue: 380, revenue_delta_percent: 7.8 },
    day: { events: 54, previous_events: 41, events_delta_percent: 31.7, revenue: 2400, previous_revenue: 2100, revenue_delta_percent: 14.2 },
    week: { events: 310, previous_events: 280, events_delta_percent: 10.7, revenue: 14000, previous_revenue: 12500, revenue_delta_percent: 12 },
    month: { events: 980, previous_events: 900, events_delta_percent: 8.8, revenue: 52000, previous_revenue: 47000, revenue_delta_percent: 10.6 },
  },
  distributions: {
    by_product_or_service: [{ key: "Café filtre", value: 40 }, { key: "Viennoiseries", value: 28 }, { key: "Boissons froides", value: 17 }],
    by_event_type: [{ key: "SaleCreated", value: 60 }, { key: "PaymentSettled", value: 31 }],
    by_site: [{ key: "Montréal", value: 52 }, { key: "Québec", value: 29 }],
    by_category: [{ key: "retail", value: 81 }],
  },
  recent_events: [], demo_events: [],
  sources: [{ id: "s1", name: "Caisse POS (fixture)", mode: "webhook_api", provider: "pos", connection_status: "connected", is_live: true, freshness_label_fr: "Connecté", freshness_label_en: "Connected", refresh_frequency_sec: 30, events_processed_count: 214, error_count: 0 }],
  establishments: [], triggered_alerts: [], recommendations: [], module_links: [],
  setup_assistant: { has_live_source: true, has_real_ops: true },
  demo_mode: { enabled: false, isolated: true, affects_kpis: false, accounting_writes: false, demo_event_count: 0 },
  open_dead_letters_count: 0, metrics: { avg_ingestion_latency_ms: 18.4, duplicates_prevented: 1, active_sse_connections: 1 }, empty: false,
};

const report = { surface: SURFACE, base_url: BASE_URL, generated_at: new Date().toISOString(), themes: {}, failures: [] };
const fail = (theme, viewport, message) => {
  report.failures.push({ theme, viewport, message });
  console.log(`FAIL ${theme} ${viewport}: ${message}`);
};

async function contrastAudit(page) {
  return page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    const parse = (css) => {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = "#000";
      ctx.fillStyle = css;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
      return { r, g, b, a: a / 255 };
    };
    const over = (top, bottom) => {
      const a = top.a + bottom.a * (1 - top.a);
      if (a === 0) return { r: 0, g: 0, b: 0, a: 0 };
      const mixc = (t, b2) => (t * top.a + b2 * bottom.a * (1 - top.a)) / a;
      return { r: mixc(top.r, bottom.r), g: mixc(top.g, bottom.g), b: mixc(top.b, bottom.b), a };
    };
    const lum = ({ r, g, b }) => {
      const ch = (v) => { const n = v / 255; return n <= 0.03928 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4; };
      return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
    };
    const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
    const page = { r: 255, g: 255, b: 255, a: 1 };
    const body = parse(getComputedStyle(document.body).backgroundColor);
    const root = parse(getComputedStyle(document.documentElement).backgroundColor);
    const base = over(body, over(root, page));
    const failures = new Map();
    let checked = 0;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (!node.textContent || !node.textContent.trim()) continue;
      const el = node.parentElement;
      if (!el || el.closest("script,style,noscript,canvas,svg,[aria-hidden='true'],[data-contrast-ignore]")) continue;
      if (el.closest(":disabled,[aria-disabled='true']")) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width < 1 || rect.height < 1) continue;
      const style = getComputedStyle(el);
      if (style.visibility === "hidden" || style.display === "none" || Number(style.opacity) === 0) continue;
      let gradient = false;
      let bg = { r: 0, g: 0, b: 0, a: 0 };
      const chain = [];
      for (let cur = el; cur; cur = cur.parentElement) chain.push(cur);
      for (const cur of chain) {
        const cs = getComputedStyle(cur);
        if (cs.backgroundImage && cs.backgroundImage !== "none" && /gradient|url\(/.test(cs.backgroundImage)) {
          const paint = parse(cs.backgroundColor);
          if (paint.a < 1) { gradient = true; break; }
        }
        bg = over(bg, parse(cs.backgroundColor));
        if (bg.a >= 0.999) break;
      }
      if (gradient) continue;
      bg = over(bg, base);
      let fg = parse(style.color);
      let opacity = 1;
      for (let cur = el; cur; cur = cur.parentElement) opacity *= Number(getComputedStyle(cur).opacity || 1);
      fg = { ...fg, a: fg.a * opacity };
      fg = over(fg, bg);
      const size = parseFloat(style.fontSize);
      const bold = Number(style.fontWeight) >= 700;
      const large = size >= 24 || (size >= 18.66 && bold);
      const min = large ? 3 : 4.5;
      checked += 1;
      const value = ratio(fg, bg);
      if (value < min) {
        const key = `${el.tagName.toLowerCase()}|${String(el.className).slice(0, 80)}|${style.color}|${bg.r | 0},${bg.g | 0},${bg.b | 0}`;
        const entry = failures.get(key) || { count: 0, ratio: value, min, tag: el.tagName.toLowerCase(), className: String(el.className).slice(0, 120), color: style.color, background: `rgb(${bg.r | 0}, ${bg.g | 0}, ${bg.b | 0})`, sample: node.textContent.trim().slice(0, 40) };
        entry.count += 1;
        failures.set(key, entry);
      }
    }
    return { checked, failures: [...failures.values()].sort((a, b) => b.count - a.count).slice(0, 25) };
  });
}

async function overflowReport(page) {
  return page.evaluate(() => {
    const width = document.documentElement.clientWidth;
    return { scrollWidth: document.documentElement.scrollWidth, width };
  });
}

async function newContext(browser, viewportName) {
  const viewport = VIEWPORTS[viewportName];
  const context = await browser.newContext({
    viewport: { width: viewport.width, height: viewport.height },
    deviceScaleFactor: viewport.deviceScaleFactor,
    hasTouch: viewport.hasTouch,
    isMobile: viewport.isMobile,
    locale: "fr-CA",
  });
  await context.addCookies([
    { name: "avenqo_access_token", value: TOKEN, url: BASE_URL },
    { name: "avenqo-locale", value: "fr", url: BASE_URL },
  ]);
  await context.addInitScript(() => {
    window.localStorage.setItem("avenqo-locale", "fr");
    window.sessionStorage.setItem("avenqo-locale-explicit", "1");
  });
  if (SURFACE === "company") {
    await context.route("**/api/v1/onboarding/workspace-access", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ workspace_open: true }) }));
    await context.route("**/api/v1/live/dashboard**", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(LIVE_FIXTURE) }));
    await context.route("**/api/v1/live/stream**", (route) => route.abort());
  }
  return context;
}

async function settle(page, extra = 900) {
  await page.waitForLoadState("networkidle", { timeout: 15000 }).catch(() => {});
  await page.waitForTimeout(extra);
}

async function shot(page, dir, name, theme, viewport, options = {}) {
  mkdirSync(dir, { recursive: true });
  const path = resolve(dir, `${name}.${SHOT_EXT}`);
  const locator = options.locator;
  const opts = { path, ...(SHOT_EXT === "jpg" ? { type: "jpeg", quality: 82 } : {}) };
  if (locator) await locator.screenshot(opts); else await page.screenshot(opts);
  const overflow = await overflowReport(page);
  if (overflow.scrollWidth > overflow.width + 1) fail(theme.id, viewport, `${name}: horizontal overflow ${overflow.scrollWidth}>${overflow.width}`);
  return path;
}

async function openAdminSettings(page) {
  const clicked = await page.evaluate(() => {
    const buttons = [...document.querySelectorAll("button")];
    const target = buttons.find((b) => /Paramètres admin|Admin settings/i.test(b.textContent || "") && b.offsetParent !== null);
    if (target) { target.click(); return true; }
    return false;
  });
  if (!clicked) {
    await page.getByRole("button", { name: /menu/i }).first().click();
    await page.waitForTimeout(500);
    await page.locator("button:visible", { hasText: /Paramètres admin|Admin settings/i }).first().click();
  }
  await page.waitForTimeout(500);
}

async function stable(locator, attempts = 4) {
  for (let i = 0; ; i += 1) {
    try {
      await locator.scrollIntoViewIfNeeded();
      return;
    } catch (error) {
      if (i >= attempts) throw error;
      await new Promise((done) => setTimeout(done, 700));
    }
  }
}

async function gotoCatalog(page, viewportName) {
  if (SURFACE === "company") {
    await page.goto(`${BASE_URL}/settings`);
  } else {
    await page.goto(`${BASE_URL}/admin`);
    await settle(page, 1200);
    await openAdminSettings(page);
  }
  const explorer = page.locator("[data-avenqo-viewer]").first();
  await explorer.waitFor({ state: "attached", timeout: 30000 });
  await stable(explorer);
  await page.waitForTimeout(600);
  return explorer;
}

async function selectThroughCatalog(page, theme, viewportName, viewportCfg) {
  const explorer = page.locator("[data-avenqo-viewer]").first();
  const card = explorer.locator(`[role="button"]:has(h4:text-is("${theme.name}"))`).first();
  await stable(card);
  if (!viewportCfg.hasTouch) {
    await card.hover();
    await page.waitForTimeout(250);
    const previewed = await page.evaluate(() => document.documentElement.dataset.premiumTheme);
    if (previewed !== theme.id) fail(theme.id, viewportName, `hover preview not applied immediately (got ${previewed})`);
  }
  const putPromise = page.waitForResponse((r) => r.url().includes("/api/v1/theme-preferences") && r.request().method() === "PUT", { timeout: 15000 });
  if (viewportCfg.hasTouch) await card.tap(); else await card.click();
  const put = await putPromise;
  if (put.status() !== 200) fail(theme.id, viewportName, `PUT /theme-preferences -> ${put.status()}`);
  await page.waitForTimeout(300);
  const applied = await page.evaluate(() => document.documentElement.dataset.premiumTheme);
  if (applied !== theme.id) fail(theme.id, viewportName, `selected theme not applied (got ${applied})`);
  const selected = await card.evaluate((node) => node.className.includes("ring-2"));
  if (!selected) fail(theme.id, viewportName, "selected card has no selected ring");
  const get = await page.request.get(`${BASE_URL}/api/v1/theme-preferences`);
  const body = await get.json();
  if (body.theme_id !== theme.id || body.has_explicit_theme !== true) fail(theme.id, viewportName, `GET /theme-preferences returned ${body.theme_id}`);
  if (body.catalog_count !== 30) fail(theme.id, viewportName, `catalog_count ${body.catalog_count}`);
}

async function verifyPersistence(page, theme, viewportName, url) {
  await page.goto(url);
  await page
    .waitForFunction((id) => document.documentElement.dataset.premiumTheme === id, theme.id, { timeout: 15000 })
    .catch(() => undefined);
  const applied = await page.evaluate(() => document.documentElement.dataset.premiumTheme);
  if (applied !== theme.id) fail(theme.id, viewportName, `theme not restored after reload on ${url} (got ${applied})`);
}

async function auditPage(page, theme, viewportName, name, dir, locatorOpts) {
  if (/\/login|\/register/.test(new URL(page.url()).pathname)) {
    fail(theme.id, viewportName, `session lost: ${name} landed on ${new URL(page.url()).pathname}`);
  }
  const audit = await contrastAudit(page);
  const store = (report.themes[theme.id] ||= {});
  const key = `${SURFACE}/${viewportName}/${name}`;
  store[key] = { checked: audit.checked, failures: audit.failures };
  const path = await shot(page, dir, name, theme, viewportName, locatorOpts);
  return { audit, path };
}

const browser = await chromium.launch();
const contexts = {};
for (const viewportName of VIEWPORT_NAMES) contexts[viewportName] = await newContext(browser, viewportName);

for (const theme of THEMES) {
  console.log(`== ${theme.number}. ${theme.id}`);
  for (const viewportName of VIEWPORT_NAMES) {
    const viewportCfg = VIEWPORTS[viewportName];
    const context = contexts[viewportName];
    const page = await context.newPage();
    const dir = resolve(OUT_DIR, theme.id, SURFACE, viewportName);
    try {
      const explorer = await gotoCatalog(page, viewportName);
      await selectThroughCatalog(page, theme, viewportName, viewportCfg);
      await page.mouse.move(0, 0).catch(() => {});
      await page.waitForTimeout(400);
      await auditPage(page, theme, viewportName, "01-catalog", dir, { locator: undefined });

      const catalogUrl = SURFACE === "company" ? `${BASE_URL}/settings` : `${BASE_URL}/admin`;
      await verifyPersistence(page, theme, viewportName, catalogUrl);

      if (SURFACE === "company") {
        await page.goto(`${BASE_URL}/dashboard?mode=live`);
        await settle(page, 1500);
        await auditPage(page, theme, viewportName, "02-dashboard-live-charts", dir);
        if (viewportName !== "phone") {
          await page.goto(`${BASE_URL}/employees`);
          await settle(page, 1200);
          await auditPage(page, theme, viewportName, "03-table-team", dir);
        }
        await page.goto(`${BASE_URL}/settings`);
        await settle(page, 1200);
        const form = page.locator("select, input").first();
        await form.scrollIntoViewIfNeeded().catch(() => {});
        await auditPage(page, theme, viewportName, "04-forms-settings", dir);
        if (viewportName === "desktop") {
          await page.getByRole("button", { name: /Theme Co/ }).first().click().catch(() => {});
          await page.waitForTimeout(500);
          await auditPage(page, theme, viewportName, "05-menu-open", dir);
          await page.keyboard.press("Escape");
          await page.keyboard.press("Control+k");
          await page.waitForTimeout(700);
          await auditPage(page, theme, viewportName, "06-dialog-command-palette", dir);
          await page.keyboard.press("Escape");
        }
      } else {
        await page.goto(`${BASE_URL}/admin`);
        await settle(page, 1500);
        await auditPage(page, theme, viewportName, "02-overview", dir);
        await page.evaluate(() => {
          const target = [...document.querySelectorAll("button")].find((b) => /Platform Management/i.test(b.textContent || "") && b.offsetParent !== null);
          target?.click();
        });
        await page.waitForTimeout(1200);
        await auditPage(page, theme, viewportName, "03-platform-management-table", dir);
        if (viewportName === "desktop") {
          await page.evaluate(() => {
            const target = [...document.querySelectorAll("button")].find((b) => /Notification|Historique/i.test(b.getAttribute("aria-label") || "") && b.offsetParent !== null);
            target?.click();
          });
          await page.waitForTimeout(600);
          await auditPage(page, theme, viewportName, "04-menu-notifications", dir);
        }
      }
    } catch (error) {
      fail(theme.id, viewportName, `exception: ${String(error).split("\n")[0]}`);
      await page.screenshot({ path: resolve(dir, "error.png") }).catch(() => {});
    } finally {
      await page.close();
    }
  }
}

await browser.close();
mkdirSync(OUT_DIR, { recursive: true });
writeFileSync(resolve(OUT_DIR, `report-${SURFACE}.json`), JSON.stringify(report, null, 2));
const summary = Object.entries(report.themes).map(([id, pages]) => {
  const bad = Object.values(pages).reduce((sum, item) => sum + item.failures.reduce((n, f) => n + f.count, 0), 0);
  return { id, contrast_failures: bad };
});
console.log(JSON.stringify({ surface: SURFACE, themes: THEMES.length, functional_failures: report.failures.length, contrast: summary.filter((s) => s.contrast_failures > 0).length }, null, 2));
