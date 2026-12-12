// Visual check of the Global Atlas globe (Natural Earth textures) against the mocked API.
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

const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
const context = await browser.newContext({ viewport: { width: 1440, height: 810 }, colorScheme: "dark" });
await context.addCookies([{ name: "avenqo_access_token", value: fakeJwt(), url: BASE_URL }]);
await context.addInitScript(() => { window.localStorage.setItem("avenqo_theme_mode", "dark"); window.localStorage.setItem("avenqo-locale", "en"); });
await context.route("**/api/v1/**", (route) => { const url = new URL(route.request().url()); return route.fulfill(api(url.pathname, url, route.request())); });
const page = await context.newPage();
const textures = [];
page.on("response", (r) => { if (r.url().includes("/earth/")) textures.push(`${r.status()} ${new URL(r.url()).pathname}`); });
await page.goto(`${BASE_URL}/dashboard`, { waitUntil: "networkidle" });
await page.waitForTimeout(1500);
await page.getByRole("button", { name: /Global Atlas/i }).first().click();
await page.waitForTimeout(5000);
await page.screenshot({ path: resolve(OUT_DIR, `${LABEL}-global-atlas-natural-earth.png`) });
const box = await page.locator("canvas").first().boundingBox();
if (box) { await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2); await page.mouse.down(); await page.mouse.move(box.x + box.width / 2 + 220, box.y + box.height / 2 + 20, { steps: 12 }); await page.mouse.up(); await page.waitForTimeout(1500); await page.screenshot({ path: resolve(OUT_DIR, `${LABEL}-global-atlas-natural-earth-rotated.png`) }); }
console.log(JSON.stringify({ textures, canvas: !!box }));
await browser.close();
