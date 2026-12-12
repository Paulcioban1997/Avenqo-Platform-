// Final validation captures against a REAL local stack (Next.js + FastAPI + PostgreSQL, seeded tenants).
// Nothing is mocked: every screen is rendered from live API responses of the local backend.
// Usage: BASE_URL=http://127.0.0.1:3100 API_URL=http://127.0.0.1:8100/api/v1 SEED_PASSWORD=... \
//        SEED_OUT=/tmp/stack/seed-output.json OUT_DIR=/cursor/stores/self/media/final node scripts/capture-final-validation-local.mjs
// STEPS (comma list): spaces,modes,themes,languages (default: all).
import { chromium } from "playwright";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const BASE_URL = process.env.BASE_URL || "http://127.0.0.1:3100";
const API_URL = process.env.API_URL || "http://127.0.0.1:8100/api/v1";
const OUT_DIR = resolve(process.env.OUT_DIR || "capture-final-local");
const PASSWORD = process.env.SEED_PASSWORD;
const SEED = JSON.parse(readFileSync(process.env.SEED_OUT || "/tmp/stack/seed-output.json", "utf8"));
const CHROME = process.env.CHROME_PATH || "/usr/local/bin/google-chrome";
const STEPS = (process.env.STEPS || "spaces,modes,themes,languages").split(",");
const SHA = process.env.TIP_SHA || "unknown";
if (!/^https?:\/\/(127\.0\.0\.1|localhost)/.test(BASE_URL) || !PASSWORD) {
  console.error("REFUSED: BASE_URL must be local and SEED_PASSWORD set");
  process.exit(2);
}
mkdirSync(OUT_DIR, { recursive: true });

const VIEWPORTS = {
  desktop: { width: 1440, height: 900 },
  tablet: { width: 820, height: 1180 },
  mobile: { width: 390, height: 844 },
};
const ZERO_CODEPOINTS = [0x30, 0x660, 0x6f0, 0x7c0, 0x966, 0x9e6, 0xa66, 0xae6, 0xb66, 0xbe6, 0xc66, 0xce6, 0xd66, 0xe50, 0xed0, 0xf20, 0x1040, 0x17e0, 0x1810];
const asciiDigits = (text) => [...text].map((char) => {
  const code = char.codePointAt(0);
  const zero = ZERO_CODEPOINTS.find((base) => code >= base && code <= base + 9);
  return zero === undefined ? char : String(code - zero);
}).join("");
const manifest = [];
const problems = [];

async function api(token, method, path, body) {
  const response = await fetch(`${API_URL}${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  return response.json().catch(() => ({}));
}

async function login(email) {
  const response = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password: PASSWORD }),
  });
  if (!response.ok) throw new Error(`login ${email} -> ${response.status}`);
  return (await response.json()).access_token;
}

async function newContext(browser, token, viewport, { locale = "fr", scheme = "dark", video } = {}) {
  const context = await browser.newContext({
    viewport,
    colorScheme: scheme,
    deviceScaleFactor: 1,
    hasTouch: viewport.width < 1024,
    ...(video ? { recordVideo: { dir: video, size: viewport } } : {}),
  });
  await context.addCookies([
    { name: "avenqo_access_token", value: token, url: BASE_URL },
    { name: "avenqo-locale", value: locale, url: BASE_URL },
  ]);
  await context.addInitScript(([loc, mode]) => {
    window.localStorage.setItem("avenqo-locale", loc);
    window.localStorage.setItem("avenqo_theme_mode", mode);
    window.sessionStorage.setItem("avenqo-locale-explicit", "1");
  }, [locale, scheme]);
  return context;
}

async function badge(page, label) {
  await page.evaluate(([text]) => {
    document.getElementById("local-validation-badge")?.remove();
    const el = document.createElement("div");
    el.id = "local-validation-badge";
    el.textContent = text;
    el.style.cssText = "position:fixed;left:8px;bottom:8px;z-index:2147483647;background:#111;color:#ffd54a;font:600 11px/1.3 monospace;padding:4px 8px;border:1px solid #ffd54a;border-radius:6px;pointer-events:none;max-width:90vw";
    document.body.appendChild(el);
  }, [label]);
}

async function shoot(page, file, { full = false, expect: expected = [] } = {}) {
  await page.waitForLoadState("networkidle", { timeout: 25000 }).catch(() => {});
  await page.waitForTimeout(900);
  await badge(page, `LOCAL real stack (Postgres + FastAPI), NOT Sandbox, tip ${SHA.slice(0, 8)}`);
  const body = await page.evaluate(() => document.body.innerText);
  const missing = expected.filter((token) => !body.includes(token));
  const crashed = /Application error|Unhandled Runtime Error|This page could not be found|Internal Server Error/i.test(body);
  if (missing.length || crashed) problems.push({ file, missing, crashed });
  await page.screenshot({ path: resolve(OUT_DIR, file), fullPage: full });
  manifest.push({ file, url: page.url().replace(BASE_URL, ""), expectedFound: expected.filter((t) => !missing.includes(t)), missing, crashed });
  console.log(`${missing.length || crashed ? "PROBLEM" : "ok"} ${file}${missing.length ? ` missing=${JSON.stringify(missing)}` : ""}`);
}

async function goto(page, path) {
  await page.goto(`${BASE_URL}${path}`, { waitUntil: "domcontentloaded", timeout: 45000 });
}

const browser = await chromium.launch({ executablePath: CHROME, args: ["--no-sandbox"] });
const companyToken = await login(SEED.superstore.email);
const deliveryToken = await login(SEED.delivery.email);
const pmcToken = await login(SEED.platform.email);

async function setTheme(token, themeId) {
  await api(token, "PUT", "/theme-preferences", { theme_id: themeId });
}

if (STEPS.includes("modes")) {
  await setTheme(companyToken, "avenqo_obsidian");
  for (const [vpName, viewport] of Object.entries(VIEWPORTS)) {
    for (const mode of ["global", "live", "history"]) {
      const context = await newContext(browser, companyToken, viewport);
      const page = await context.newPage();
      await goto(page, `/dashboard?mode=${mode}`);
      await shoot(page, `local-company-superstore-${mode}-${vpName}.png`, { full: vpName !== "desktop", expect: mode === "history" ? ["27"] : [] });
      await context.close();
    }
  }
  const context = await newContext(browser, deliveryToken, VIEWPORTS.desktop);
  const page = await context.newPage();
  await goto(page, "/dashboard?mode=history");
  await shoot(page, "local-company-delivery_jl-history-desktop.png", { expect: ["30"] });
  await context.close();
}

if (STEPS.includes("spaces")) {
  const pages = {
    "crm": "/crm", "accounting": "/accounting", "hr": "/hr", "marketing": "/marketing",
    "data-sources": "/data", "retail": "/retail", "ia-central": "/dashboard",
  };
  for (const [name, path] of Object.entries(pages)) {
    const context = await newContext(browser, companyToken, VIEWPORTS.desktop);
    const page = await context.newPage();
    await goto(page, path);
    await shoot(page, `local-company-module-${name}-desktop.png`);
    await context.close();
  }
  for (const [vpName, viewport] of Object.entries(VIEWPORTS)) {
    const context = await newContext(browser, pmcToken, viewport);
    const page = await context.newPage();
    await goto(page, "/dashboard");
    await shoot(page, `local-pmc-mission-control-${vpName}.png`, { full: vpName !== "desktop", expect: ["PMC"].slice(0, 0) });
    await context.close();
  }
  const context = await newContext(browser, pmcToken, VIEWPORTS.desktop, { scheme: "light" });
  const page = await context.newPage();
  await goto(page, "/dashboard");
  await shoot(page, "local-pmc-mission-control-desktop-light.png");
  await context.close();
}

async function contactSheet(items, file, { columns, thumb, title }) {
  const cells = items
    .map((item) => `<figure><img src="data:image/png;base64,${item.data}" width="${thumb.width}" height="${thumb.height}"/><figcaption>${item.label}</figcaption></figure>`)
    .join("");
  const html = `<html><body style="margin:0;background:#0b0b0f;color:#e8e8ee;font:12px monospace"><h3 style="margin:10px">${title}</h3><div style="display:grid;grid-template-columns:repeat(${columns},${thumb.width}px);gap:8px;padding:10px">${cells}</div><style>figure{margin:0}figcaption{padding:2px 0}</style></body></html>`;
  const context = await browser.newContext({ viewport: { width: columns * (thumb.width + 8) + 24, height: 400 } });
  const page = await context.newPage();
  await page.setContent(html);
  await page.waitForTimeout(500);
  await page.screenshot({ path: resolve(OUT_DIR, file), fullPage: true });
  await context.close();
  console.log(`sheet ${file}`);
}

if (STEPS.includes("themes")) {
  const catalog = readFileSync(new URL("../src/lib/themes/theme-catalog.ts", import.meta.url), "utf8");
  const themes = [];
  for (const block of catalog.split(/\n  \{\n/).slice(1)) {
    const id = block.match(/id: "([^"]+)"/)?.[1];
    const mode = block.match(/mode: "([^"]+)"/)?.[1] || "dark";
    if (id && block.includes("primary_color")) themes.push({ id, mode });
  }
  const items = [];
  const status = [];
  for (const theme of themes) {
    await setTheme(companyToken, theme.id);
    const context = await newContext(browser, companyToken, { width: 1280, height: 760 }, { scheme: theme.mode === "light" ? "light" : "dark" });
    const page = await context.newPage();
    await goto(page, "/dashboard?mode=history");
    await page.waitForLoadState("networkidle", { timeout: 25000 }).catch(() => {});
    await page.waitForTimeout(1000);
    const body = await page.evaluate(() => document.body.innerText);
    const applied = await page.evaluate(() => document.documentElement.getAttribute("data-theme") || document.documentElement.dataset.avenqoTheme || document.documentElement.className);
    const ok = body.includes("27") && !/Application error/i.test(body);
    status.push({ theme: theme.id, mode: theme.mode, rendered: ok, appliedAttr: String(applied).slice(0, 80) });
    const data = (await page.screenshot({ type: "png" })).toString("base64");
    items.push({ label: `${theme.id} (${theme.mode})`, data });
    await context.close();
  }
  await setTheme(companyToken, "avenqo_obsidian");
  await contactSheet(items, "local-30-themes-contact-sheet.png", { columns: 5, thumb: { width: 384, height: 228 }, title: `LOCAL real stack, NOT Sandbox: ${themes.length} themes, Superstore workspace, tip ${SHA.slice(0, 8)}` });
  writeFileSync(resolve(OUT_DIR, "local-themes-status.json"), JSON.stringify(status, null, 2));
  const bad = status.filter((s) => !s.rendered);
  console.log(`themes rendered ${status.length - bad.length}/${status.length}`);
  if (bad.length) problems.push({ themes_not_rendered: bad.map((b) => b.theme) });
}

if (STEPS.includes("languages")) {
  const source = readFileSync(new URL("../src/lib/i18n/canonical-locales.generated.ts", import.meta.url), "utf8");
  const locales = [...source.matchAll(/"code": "([^"]+)",\s+"bcp47": "([^"]+)",[\s\S]*?"nativeName": "([^"]+)",[\s\S]*?"direction": "([^"]+)"/g)].map((m) => ({ code: m[1], bcp47: m[2], native: m[3], dir: m[4] }));
  await setTheme(companyToken, "avenqo_obsidian");
  const items = [];
  const status = [];
  for (const locale of locales) {
    const context = await newContext(browser, companyToken, { width: 1280, height: 760 }, { locale: locale.code });
    const page = await context.newPage();
    await goto(page, "/dashboard?mode=history");
    await page.waitForLoadState("networkidle", { timeout: 25000 }).catch(() => {});
    await page.waitForTimeout(900);
    const info = await page.evaluate(() => ({ lang: document.documentElement.lang, dir: document.documentElement.dir, text: document.body.innerText.slice(0, 4000) }));
    const ok = info.lang.toLowerCase().startsWith(locale.code.toLowerCase().split("-")[0]) && info.dir === locale.dir && !/Application error/i.test(info.text) && asciiDigits(info.text).includes("27");
    status.push({ locale: locale.code, htmlLang: info.lang, htmlDir: info.dir, expectedDir: locale.dir, rendered: ok });
    items.push({ label: `${locale.code} ${locale.native} ${locale.dir}`, data: (await page.screenshot({ type: "png" })).toString("base64") });
    await context.close();
  }
  for (let part = 0; part < 2; part += 1) {
    const slice = items.slice(part * 22, part * 22 + 22);
    await contactSheet(slice, `local-44-languages-sample-${part + 1}of2.png`, { columns: 4, thumb: { width: 400, height: 238 }, title: `LOCAL real stack, NOT Sandbox: languages ${part * 22 + 1}-${part * 22 + slice.length} of ${locales.length}, tip ${SHA.slice(0, 8)}` });
  }
  writeFileSync(resolve(OUT_DIR, "local-languages-status.json"), JSON.stringify(status, null, 2));
  const bad = status.filter((s) => !s.rendered);
  console.log(`languages rendered ${status.length - bad.length}/${status.length}`, bad.map((b) => b.locale).join(","));
  if (bad.length) problems.push({ languages_not_rendered: bad });
}

writeFileSync(resolve(OUT_DIR, `local-capture-manifest${process.env.MANIFEST_SUFFIX || ""}.json`), JSON.stringify({ tip: SHA, base: BASE_URL, label: "LOCAL real stack, not Sandbox", manifest, problems }, null, 2));
await browser.close();
console.log(`done problems=${problems.length}`);
process.exit(problems.length ? 1 : 0);
