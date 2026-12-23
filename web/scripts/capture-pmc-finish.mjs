// Interactive visual check of PMC Mission Control (charts, theme picker, locales) against the mocked API.
// Usage: BASE_URL=http://localhost:3100 OUT_DIR=/tmp/shots LABEL=finish node scripts/capture-pmc-finish.mjs
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { adminIdentity, buildOverview, catalog, metricsAvailability, metricsIncidents, metricsMrrHistory, metricsStats, notifications } from "./pmc-fixture.mjs";

const BASE_URL = process.env.BASE_URL || "http://localhost:3100";
const OUT_DIR = process.env.OUT_DIR || resolve("capture-pmc");
const LABEL = process.env.LABEL || "finish";
const PARTIAL = process.env.PARTIAL === "1";
const VIDEO_DIR = process.env.VIDEO_DIR;
mkdirSync(OUT_DIR, { recursive: true });

const json = (body, status = 200) => ({ status, contentType: "application/json", body: JSON.stringify(body) });
const fakeJwt = () => {
  const encode = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
  return `${encode({ alg: "none", typ: "JWT" })}.${encode({ sub: adminIdentity.user.id, exp: Math.floor(Date.now() / 1000) + 86400 })}.fixture`;
};
let savedTheme = null;
function api(path, url, request) {
  if (path === "/api/v1/auth/me") return json(adminIdentity);
  if (path === "/api/v1/platform/overview") return json(buildOverview());
  if (path === "/api/v1/platform/notifications") return json(notifications);
  if (path === "/api/v1/platform/catalog") return json(catalog);
  if (path === "/api/v1/platform/metrics/mrr-history") return json(metricsMrrHistory());
  if (path === "/api/v1/platform/metrics/availability") return json(metricsAvailability({ partial: PARTIAL }));
  if (path === "/api/v1/platform/metrics/incidents") return json(metricsIncidents());
  if (path === "/api/v1/platform/metrics/stats") return json(metricsStats(url.searchParams.get("view") || "commercial"));
  if (path === "/api/v1/theme-preferences") {
    if (request.method() === "PUT") { savedTheme = JSON.parse(request.postData()).theme_id; return json({ theme_id: savedTheme }); }
    return json({ theme_id: savedTheme });
  }
  if (path === "/api/v1/billing/ai-credits") return json({ remaining: 0, limit: 0, used: 0 });
  return json({ detail: `fixture: unmocked ${path}` }, 404);
}

const browser = await chromium.launch();
async function open({ scheme = "dark", locale = "fr", viewport = { width: 1440, height: 810 }, video = false } = {}) {
  const context = await browser.newContext({
    viewport, colorScheme: scheme, deviceScaleFactor: 1,
    ...(video && VIDEO_DIR ? { recordVideo: { dir: VIDEO_DIR, size: viewport } } : {}),
  });
  await context.addCookies([{ name: "avenqo_access_token", value: fakeJwt(), url: BASE_URL }]);
  await context.addInitScript(([mode, lang]) => {
    window.localStorage.setItem("avenqo_theme_mode", mode);
    window.localStorage.setItem("avenqo-locale", lang);
    const cursor = document.createElement("div");
    cursor.style.cssText = "position:fixed;z-index:2147483647;width:16px;height:16px;border-radius:50%;background:rgba(255,80,80,.75);border:2px solid #fff;pointer-events:none;left:-40px;top:-40px;transform:translate(-50%,-50%)";
    addEventListener("DOMContentLoaded", () => document.body.appendChild(cursor));
    addEventListener("mousemove", (event) => { cursor.style.left = `${event.clientX}px`; cursor.style.top = `${event.clientY}px`; }, true);
  }, [scheme, locale]);
  await context.route("**/api/v1/**", (route) => {
    const url = new URL(route.request().url());
    return route.fulfill(api(url.pathname, url, route.request()));
  });
  const page = await context.newPage();
  await page.goto(`${BASE_URL}/dashboard`, { waitUntil: "networkidle" });
  await page.waitForTimeout(2500);
  return { context, page };
}
const shot = (page, name) => page.screenshot({ path: resolve(OUT_DIR, `${LABEL}-${name}.png`) });

if (PARTIAL) {
  const { context, page } = await open({});
  await shot(page, "availability-partial-dashboard");
  await page.getByRole("button", { name: /Incidents et sant/ }).first().click();
  await page.waitForTimeout(800);
  await page.screenshot({ path: resolve(OUT_DIR, `${LABEL}-availability-partial-incidents.png`), fullPage: true });
  await context.close();
  await browser.close();
  process.exit(0);
}

for (const scheme of ["dark", "light"]) {
  const { context, page } = await open({ scheme });
  await shot(page, `desktop-${scheme}`);
  await page.screenshot({ path: resolve(OUT_DIR, `${LABEL}-desktop-${scheme}-full.png`), fullPage: true });
  await context.close();
}

{
  const { context, page } = await open({ video: true });
  const tabs = page.getByTestId("mission-revenue").getByRole("tab");
  await tabs.nth(2).hover(); await tabs.nth(2).click();
  const chart = page.getByTestId("mission-mrr-chart");
  const box = await chart.boundingBox();
  await page.mouse.move(box.x + box.width * 0.35, box.y + box.height * 0.5, { steps: 12 });
  await page.mouse.move(box.x + box.width * 0.8, box.y + box.height * 0.5, { steps: 12 });
  await page.waitForTimeout(400);
  await shot(page, "mrr-tooltip-hover");
  await page.getByTestId("mission-revenue").getByRole("button", { name: "6 mois" }).click();
  await chart.focus();
  await page.keyboard.press("Home"); await page.keyboard.press("ArrowRight");
  await page.waitForTimeout(300);
  await shot(page, "mrr-keyboard-6m");
  await tabs.nth(3).click();
  await page.waitForTimeout(500);
  await shot(page, "mrr-movements");
  await page.getByTestId("mission-theme-trigger").hover();
  await page.getByTestId("mission-theme-trigger").click();
  await page.waitForTimeout(500);
  await shot(page, "theme-picker-open");
  const options = page.getByTestId("mission-theme-menu").getByRole("option");
  await options.nth(4).hover(); await page.waitForTimeout(300);
  await options.nth(4).click();
  await page.waitForTimeout(600);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(500);
  await shot(page, "theme-picked");
  await page.mouse.move(700, 400);
  const video = page.video();
  await context.close();
  if (video) console.log("video", await video.path());
}

for (const [locale, scheme, extra] of [["ar", "dark", {}], ["ja", "light", {}], ["fr", "dark", { viewport: { width: 390, height: 844 } }]]) {
  const { context, page } = await open({ scheme, locale, ...extra });
  await shot(page, `locale-${locale}-${extra.viewport ? "mobile-" : ""}${scheme}`);
  if (locale === "ar") {
    await page.getByTestId("mission-theme-trigger").click();
    await page.waitForTimeout(400);
    await shot(page, "locale-ar-theme-picker");
  }
  await context.close();
}
await browser.close();
