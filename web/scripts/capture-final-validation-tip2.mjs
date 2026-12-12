// Second-pass LOCAL captures on the real local stack: reliability method panel (company space) and Enterprise Intelligence tabs.
// Env: BASE_URL, API_URL, SEED_PASSWORD, SEED_OUT, OUT_DIR, CHROME_PATH, TIP_SHA
import { chromium } from "playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const BASE_URL = process.env.BASE_URL || "http://127.0.0.1:3100";
const API_URL = process.env.API_URL || "http://127.0.0.1:8100/api/v1";
const OUT_DIR = resolve(process.env.OUT_DIR || "capture-final-local");
const PASSWORD = process.env.SEED_PASSWORD;
const SEED = JSON.parse(readFileSync(process.env.SEED_OUT || "/tmp/stack/seed-output.json", "utf8"));
const SHA = (process.env.TIP_SHA || "unknown").slice(0, 8);
if (!/^https?:\/\/(127\.0\.0\.1|localhost)/.test(BASE_URL) || !PASSWORD) { console.error("REFUSED"); process.exit(2); }
mkdirSync(OUT_DIR, { recursive: true });
const VIEWPORTS = { desktop: { width: 1440, height: 900 }, tablet: { width: 820, height: 1180 }, mobile: { width: 390, height: 844 } };
const problems = [];
const manifest = [];

const login = async (email) => {
  const r = await fetch(`${API_URL}/auth/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password: PASSWORD }) });
  if (!r.ok) throw new Error(`login ${r.status}`);
  return (await r.json()).access_token;
};
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || "/usr/local/bin/google-chrome", args: ["--no-sandbox"] });
const token = await login(SEED.superstore.email);

async function open(viewport, path) {
  const context = await browser.newContext({ viewport, colorScheme: "dark", deviceScaleFactor: 1, hasTouch: viewport.width < 1024 });
  await context.addCookies([{ name: "avenqo_access_token", value: token, url: BASE_URL }, { name: "avenqo-locale", value: "fr", url: BASE_URL }]);
  await context.addInitScript(() => { localStorage.setItem("avenqo-locale", "fr"); localStorage.setItem("avenqo_theme_mode", "dark"); sessionStorage.setItem("avenqo-locale-explicit", "1"); });
  const page = await context.newPage();
  await page.goto(`${BASE_URL}${path}`, { waitUntil: "domcontentloaded", timeout: 45000 });
  await page.waitForLoadState("networkidle", { timeout: 25000 }).catch(() => {});
  await page.waitForTimeout(1200);
  return { context, page };
}
async function shoot(page, file, expected = []) {
  await page.evaluate((t) => { document.getElementById("lb")?.remove(); const e = document.createElement("div"); e.id = "lb"; e.textContent = t; e.style.cssText = "position:fixed;left:8px;bottom:8px;z-index:2147483647;background:#111;color:#ffd54a;font:600 11px monospace;padding:4px 8px;border:1px solid #ffd54a;border-radius:6px;pointer-events:none"; document.body.appendChild(e); }, `LOCAL real stack (Postgres + FastAPI), NOT Sandbox, tip ${SHA}`);
  const body = await page.evaluate(() => document.body.innerText);
  const missing = expected.filter((x) => !body.includes(x));
  const crashed = /Application error|Unhandled Runtime Error|This page could not be found|Internal Server Error/i.test(body);
  if (missing.length || crashed) problems.push({ file, missing, crashed });
  await page.screenshot({ path: resolve(OUT_DIR, file), fullPage: false });
  manifest.push({ file, url: page.url().replace(BASE_URL, ""), missing, crashed });
  console.log(`${missing.length || crashed ? "PROBLEM" : "ok"} ${file}`);
}

for (const [vp, viewport] of Object.entries(VIEWPORTS)) {
  const { context, page } = await open(viewport, "/dashboard?mode=history");
  const toggle = page.getByTestId("reliability-method-toggle").first();
  if (await toggle.count()) {
    await toggle.scrollIntoViewIfNeeded();
    await toggle.click();
    await page.waitForTimeout(800);
    await shoot(page, `local-company-reliability-panel-open-${vp}.png`, ["27"]);
  } else {
    problems.push({ file: `reliability-${vp}`, missing: ["reliability-method-toggle"], crashed: false });
    console.log(`PROBLEM no reliability toggle ${vp}`);
  }
  await context.close();
}
for (const tab of ["overview", "sector", "forecasts", "anomalies", "recommendations"]) {
  const { context, page } = await open(VIEWPORTS.desktop, `/enterprise-intelligence${tab === "overview" ? "" : `?tab=${tab}`}`);
  await shoot(page, `local-company-enterprise-intelligence-${tab}-desktop.png`);
  await context.close();
}
for (const vp of ["tablet", "mobile"]) {
  const { context, page } = await open(VIEWPORTS[vp], "/enterprise-intelligence");
  await shoot(page, `local-company-enterprise-intelligence-overview-${vp}.png`);
  await context.close();
}
writeFileSync(resolve(OUT_DIR, "local-capture-manifest-tip2.json"), JSON.stringify({ tip: SHA, label: "LOCAL real stack, not Sandbox", manifest, problems }, null, 2));
await browser.close();
console.log(`done problems=${problems.length}`);
process.exit(problems.length ? 1 : 0);
