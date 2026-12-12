// Visual validation of the company workspace against the founder mockup.
// Usage: BASE_URL=http://localhost:3100 OUT_DIR=/tmp/shots node scripts/capture-company-workspace.mjs [label]
// Every /api/v1 request is answered by scripts/visual/company-fixtures.mjs (clearly identified test data).
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { apiResponse, USER_ID, json } from "./visual/company-fixtures.mjs";

const BASE_URL = process.env.BASE_URL || "http://localhost:3100";
const OUT_DIR = resolve(process.env.OUT_DIR || "capture-company-workspace");
const CHROME = process.env.CHROME_PATH || "/usr/local/bin/google-chrome";
const ONLY = process.env.ONLY ? process.env.ONLY.split(",") : null;
mkdirSync(OUT_DIR, { recursive: true });

const fakeJwt = () => {
  const encode = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
  return `${encode({ alg: "none", typ: "JWT" })}.${encode({ sub: USER_ID, exp: Math.floor(Date.now() / 1000) + 86400 })}.fixture`;
};

async function newContext(browser, { width, height, locale = "fr", theme = "avenqo_obsidian", mode = "dark", empty = false, plan = "professional", video = "", sector = "retail", modules = null }) {
  const context = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor: 1,
    hasTouch: width < 1024,
    ...(video ? { recordVideo: { dir: video, size: { width, height } } } : {}),
  });
  await context.addCookies([
    { name: "avenqo_access_token", value: fakeJwt(), url: BASE_URL },
    { name: "avenqo-locale", value: locale, url: BASE_URL },
  ]);
  await context.addInitScript(([loc, themeMode]) => {
    window.localStorage.setItem("avenqo-locale", loc);
    window.localStorage.setItem("avenqo_theme_mode", themeMode);
    window.sessionStorage.setItem("avenqo-locale-explicit", "1");
  }, [locale, mode]);
  await context.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/v1/live/stream") return route.abort();
    if (route.request().method() === "POST" && url.pathname.includes("/ai/central/conversations/")) {
      return route.fulfill(json({ answer: "Réponse de test IA Central (fixture).", status: "success", tool_outcomes: [], grounded_source: "Boutique en ligne (fixture)" }));
    }
    if (route.request().method() === "POST" && url.pathname === "/api/v1/ai/chat/conversations") {
      return route.fulfill(json({ id: "conv-fixture-1", title: "Fixture" }));
    }
    return route.fulfill(apiResponse(url.pathname, { theme, plan, empty, sector, modules }));
  });
  await context.route("**/api/auth/**", (route) => route.fulfill(json({ ok: true })));
  return context;
}

const SCENES = [
  { name: "desktop-1440-history", width: 1440, height: 810, path: "/dashboard?mode=history" },
  { name: "desktop-1024-history", width: 1024, height: 576, path: "/dashboard?mode=history" },
  { name: "tablet-820-history", width: 820, height: 1180, path: "/dashboard?mode=history", full: true },
  { name: "mobile-390-history", width: 390, height: 844, path: "/dashboard?mode=history", full: true },
  { name: "desktop-1440-live", width: 1440, height: 810, path: "/dashboard?mode=live" },
  { name: "desktop-1440-global", width: 1440, height: 810, path: "/dashboard?mode=global" },
  { name: "desktop-1440-history-light", width: 1440, height: 810, path: "/dashboard?mode=history", mode: "light", theme: "aurora_light" },
  { name: "desktop-1440-history-empty", width: 1440, height: 810, path: "/dashboard?mode=history", empty: true },
  { name: "desktop-1440-history-en", width: 1440, height: 810, path: "/dashboard?mode=history", locale: "en" },
  { name: "desktop-1440-history-ar-rtl", width: 1440, height: 810, path: "/dashboard?mode=history", locale: "ar" },
  { name: "desktop-1440-history-full", width: 1440, height: 810, path: "/dashboard?mode=history", full: true },
];

// FINAL=1: the three data modes on the five reference screens, full page (readability first, normal scrolling).
if (process.env.FINAL === "1") {
  SCENES.length = 0;
  const screens = [["desktop-1920", 1920, 1080], ["desktop-1440", 1440, 810], ["desktop-1024", 1024, 576], ["tablet-820", 820, 1180], ["mobile-390", 390, 844]];
  for (const mode of ["global", "live", "history"]) {
    for (const [device, width, height] of screens) SCENES.push({ name: `${mode}-${device}`, width, height, path: `/dashboard?mode=${mode}`, full: true });
  }
  const toggle = "[data-testid=reliability-method-toggle]";
  SCENES.push({ name: "reliability-method-desktop-1440", width: 1440, height: 810, path: "/dashboard?mode=history", click: toggle });
  SCENES.push({ name: "reliability-method-mobile-390", width: 390, height: 844, path: "/dashboard?mode=history", click: toggle });
  SCENES.push({ name: "reliability-method-rtl-ar-1440", width: 1440, height: 810, path: "/dashboard?mode=history", locale: "ar", click: toggle });
  SCENES.push({ name: "reliability-method-light-en-1440", width: 1440, height: 810, path: "/dashboard?mode=history", locale: "en", mode: "light", theme: "aurora_light", click: toggle });
}

// SECTORS=1: a non-retail sector on the Base plan (2 modules) next to the retail Professional workspace.
if (process.env.SECTORS === "1") {
  SCENES.length = 0;
  for (const [device, width, height] of [["desktop-1440", 1440, 810], ["tablet-820", 820, 1180], ["mobile-390", 390, 844]]) {
    SCENES.push({ name: `sector-clinic-base-${device}`, width, height, path: "/dashboard?mode=history", full: true, sector: "clinic", plan: "base", modules: ["crm", "accounting"] });
  }
}

// SERIES=1: KPI mini charts for customers and conversion, and the same workspace when the API has no such series.
if (process.env.SERIES === "1") {
  SCENES.length = 0;
  for (const [device, width, height] of [["desktop-1440", 1440, 810], ["mobile-390", 390, 844]]) {
    SCENES.push({ name: `series-customers-conversion-${device}`, width, height, path: "/dashboard?mode=history", full: true });
    SCENES.push({ name: `series-absent-honest-${device}`, width, height, path: "/dashboard?mode=history", full: true, sector: "retail_noseries" });
  }
}

// LOCALES=1: every canonical locale on desktop and phone (layout overflow, direction, tiny text).
if (process.env.LOCALES === "1") {
  SCENES.length = 0;
  const codes = "fr en es pt fr-FR en-GB ro de it nl pl ru uk el sv tr cs ka hy ar ar-EG he fa sw am af ha zh ja ko hi bn ur ta pa ne vi th id ms tl my km mn".split(" ");
  for (const locale of codes) {
    SCENES.push({ name: `locale-${locale}-1440`, width: 1440, height: 810, path: "/dashboard?mode=history", locale });
    SCENES.push({ name: `locale-${locale}-390`, width: 390, height: 844, path: "/dashboard?mode=history", locale });
  }
}

// THEME_AUDIT=1: one capture per catalog theme (30) plus WCAG contrast checks of the key text pairs.
const AUDIT = process.env.THEME_AUDIT === "1";
if (AUDIT) {
  const catalog = readFileSync(new URL("../src/lib/themes/theme-catalog.ts", import.meta.url), "utf8");
  const themes = {};
  for (const block of catalog.split(/\n  \{\n/).slice(1)) {
    const field = (key) => block.match(new RegExp(`${key}: "([^"]+)"`))?.[1];
    const id = field("id");
    if (id && field("primary_color")) themes[id] = { primary_color: field("primary_color"), secondary_color: field("secondary_color"), accent_color: field("accent_color"), mode: field("mode") };
  }
  globalThis.__VISUAL_THEMES__ = themes;
  SCENES.length = 0;
  for (const [id, value] of Object.entries(themes)) {
    SCENES.push({ name: `theme-${id}`, width: 1440, height: 810, path: "/dashboard?mode=history", theme: id, mode: value.mode, audit: true });
  }
}
const auditRows = [];

async function contrastAudit(page) {
  return page.evaluate(() => {
    const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    const parse = (value) => {
      if (!value || value === "transparent") return { r: 0, g: 0, b: 0, a: 0 };
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = "#000";
      ctx.fillStyle = value;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
      return { r, g, b, a: a / 255 };
    };
    const lum = ({ r, g, b }) => {
      const f = (c) => { const v = c / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
      return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
    };
    const backgroundOf = (el) => {
      for (let node = el; node; node = node.parentElement) {
        const c = parse(getComputedStyle(node).backgroundColor);
        if (c && c.a > 0.85) return c;
      }
      return parse(getComputedStyle(document.body).backgroundColor) ?? { r: 0, g: 0, b: 0, a: 1 };
    };
    const probes = [
      ["greeting", "h1"],
      ["kpi-value", "[data-testid=dashboard-kpi-grid] .pw-card"],
      ["panel-title", "[data-testid=trend-panel] h2, [data-testid=trend-panel] .pw-card-title"],
      ["status-ok", "[data-testid=status-panel] li span:nth-child(2)"],
    ];
    const results = {};
    for (const [name, selector] of probes) {
      const el = document.querySelector(selector);
      if (!el) { results[name] = null; continue; }
      const fg = parse(getComputedStyle(el).color);
      const bg = backgroundOf(el);
      const [hi, lo] = [lum(fg), lum(bg)].sort((a, b) => b - a);
      results[name] = Number(((hi + 0.05) / (lo + 0.05)).toFixed(2));
    }
    const muted = document.querySelector(".pw-root [class*='text-(--pw-muted)']");
    if (muted) {
      const fg = parse(getComputedStyle(muted).color);
      const bg = backgroundOf(muted);
      const [hi, lo] = [lum(fg), lum(bg)].sort((a, b) => b - a);
      results.muted = Number(((hi + 0.05) / (lo + 0.05)).toFixed(2));
    }
    return results;
  });
}


// DEMO=1 VIDEO_DIR=/tmp/video: short walkthrough recording (visible cursor, hover/click every control that is used).
if (process.env.DEMO === "1") {
  const browser = await chromium.launch({ executablePath: CHROME, args: ["--no-sandbox"] });
  const context = await newContext(browser, { width: 1440, height: 810, video: process.env.VIDEO_DIR || "/tmp/video" });
  await context.addInitScript(() => {
    window.addEventListener("DOMContentLoaded", () => {
      const dot = document.createElement("div");
      dot.style.cssText = "position:fixed;z-index:2147483647;width:18px;height:18px;margin:-9px 0 0 -9px;border-radius:50%;background:rgba(255,80,80,.85);border:2px solid #fff;box-shadow:0 0 8px #000;pointer-events:none;left:-50px;top:-50px;transition:transform .08s";
      document.documentElement.appendChild(dot);
      window.addEventListener("mousemove", (event) => { dot.style.left = `${event.clientX}px`; dot.style.top = `${event.clientY}px`; }, true);
      window.addEventListener("mousedown", () => { dot.style.transform = "scale(.7)"; }, true);
      window.addEventListener("mouseup", () => { dot.style.transform = "scale(1)"; }, true);
    });
  });
  const page = await context.newPage();
  const go = async (locator) => {
    await locator.scrollIntoViewIfNeeded().catch(() => {});
    const box = await locator.boundingBox();
    if (box) await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 18 });
    await page.waitForTimeout(450);
  };
  await page.goto(`${BASE_URL}/dashboard?mode=history`, { waitUntil: "load" });
  await page.addStyleTag({ content: "nextjs-portal{display:none !important}" });
  await page.waitForTimeout(3500);
  for (const id of ["dashboard-kpi-grid", "trend-panel", "quality-panel", "products-panel", "region-panel", "ei-summary", "activity-panel", "status-panel"]) {
    await go(page.locator(`[data-testid="${id}"]`).first());
    await page.waitForTimeout(500);
  }
  const select = page.getByTestId("dashboard-period-selector");
  await go(select);
  await select.selectOption("7d");
  await page.waitForTimeout(900);
  await select.selectOption("custom");
  await page.waitForTimeout(1200);
  await select.selectOption("all");
  await page.waitForTimeout(900);
  await go(page.getByRole("tab", { name: /temps réel/i }));
  await page.getByRole("tab", { name: /temps réel/i }).click();
  await page.waitForTimeout(1500);
  await go(page.getByRole("tab", { name: /globales/i }));
  await page.getByRole("tab", { name: /globales/i }).click();
  await page.waitForTimeout(1500);
  await go(page.getByRole("tab", { name: /historiques/i }));
  await page.getByRole("tab", { name: /historiques/i }).click();
  await page.waitForTimeout(1500);
  await go(page.locator('[data-testid="app-sidebar"] a[href="/enterprise-intelligence"]').first());
  await page.waitForTimeout(900);
  await go(page.locator("#assistant-dock button").first());
  await page.waitForTimeout(1200);
  await context.close();
  await browser.close();
  process.exit(0);
}

// THEMESWITCH=1: runtime theme switching (hover preview of catalog themes) re-themes the live workspace without a reload.
if (process.env.THEMESWITCH === "1") {
  const browser = await chromium.launch({ executablePath: CHROME, args: ["--no-sandbox"] });
  const context = await newContext(browser, { width: 1440, height: 810 });
  const page = await context.newPage();
  await page.goto(`${BASE_URL}/settings`, { waitUntil: "load" });
  await page.addStyleTag({ content: "nextjs-portal{display:none !important}" });
  await page.waitForTimeout(3500);
  const cards = page.locator("[role=button][tabindex='0']").filter({ has: page.locator("text=/./") });
  const total = await cards.count();
  const seen = [];
  const read = () => page.evaluate(() => {
    const root = document.querySelector(".pw-root");
    const cs = getComputedStyle(root);
    return { primary: cs.getPropertyValue("--pw-primary").trim(), tenant: getComputedStyle(document.documentElement).getPropertyValue("--tenant-primary").trim(), dark: document.documentElement.classList.contains("dark"), canvas: cs.getPropertyValue("--pw-canvas").trim() };
  });
  seen.push(await read());
  const sampled = Math.min(total, 40);
  for (let i = 0; i < sampled; i += 1) {
    const card = cards.nth(i);
    if (!(await card.isVisible().catch(() => false))) continue;
    await card.scrollIntoViewIfNeeded().catch(() => {});
    await card.hover().catch(() => {});
    await page.waitForTimeout(120);
    seen.push(await read());
  }
  const distinct = new Set(seen.map((value) => `${value.tenant}|${value.dark}`));
  console.log(JSON.stringify({ cardsFound: total, samples: seen.length, distinctThemeStates: distinct.size, first: seen[0], last: seen[seen.length - 1], reloads: "none (single page load)" }, null, 2));
  await page.screenshot({ path: `${OUT_DIR}/theme-switch-hover.png` });
  await browser.close();
  process.exit(0);
}

// GLOBE=1: the interactive globe of "Données globales" (day/night terminator follows UTC, pause/zoom/drag respond).
if (process.env.GLOBE === "1") {
  const browser = await chromium.launch({ executablePath: CHROME, args: ["--no-sandbox"] });
  const results = {};
  const brightness = async (page, name) => {
    const path = `${OUT_DIR}/${name}.png`;
    const box = page.locator("canvas").first();
    await box.screenshot({ path });
    return readFileSync(path);
  };
  const shoot = async (utc, name) => {
    const context = await newContext(browser, { width: 1440, height: 810 });
    const page = await context.newPage();
    await page.clock.setFixedTime(new Date(utc));
    await page.goto(`${BASE_URL}/dashboard?mode=global`, { waitUntil: "load" });
    await page.addStyleTag({ content: "nextjs-portal{display:none !important}" });
    await page.waitForTimeout(4500);
    const pause = page.getByRole("button", { name: /pause|rotation/i }).first();
    if (await pause.count()) await pause.click();
    await page.waitForTimeout(600);
    const panel = page.locator("div.rounded-3xl:has(canvas)").first();
    await panel.screenshot({ path: `${OUT_DIR}/${name}.png` });
    const clockText = await page.locator("text=/UTC \\d\\d:\\d\\d:\\d\\d/").first().textContent();
    const dayNight = await page.locator("text=/Jour|Nuit|Day|Night/").allTextContents();
    return { context, page, clockText, dayNight: dayNight.slice(0, 3) };
  };
  const times = [["2026-12-12T03:00:00Z", "globe-utc-0300"], ["2026-12-12T09:00:00Z", "globe-utc-0900"], ["2026-12-12T15:00:00Z", "globe-utc-1500"], ["2026-12-12T21:00:00Z", "globe-utc-2100"]];
  const sizes = [];
  for (const [utc, name] of times) {
    const shot = await shoot(utc, name);
    results[name] = { clock: shot.clockText, dayNight: shot.dayNight };
    sizes.push(readFileSync(`${OUT_DIR}/${name}.png`).length);
    if (name === "globe-utc-1500") {
      const page = shot.page;
      const pressed = await page.getByRole("button", { name: /rotation/i }).first().getAttribute("aria-pressed");
      results.pauseAriaPressed = pressed;
      const canvas = page.locator("canvas").first();
      const box = await canvas.boundingBox();
      const before = await canvas.screenshot();
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width / 2 + 220, box.y + box.height / 2 + 40, { steps: 12 });
      await page.mouse.up();
      await page.waitForTimeout(500);
      const afterDrag = await canvas.screenshot({ path: `${OUT_DIR}/globe-after-drag.png` });
      results.dragChangedView = !before.equals(afterDrag);
      await page.getByRole("button", { name: /zoom avant|zoom in/i }).first().click();
      await page.getByRole("button", { name: /zoom avant|zoom in/i }).first().click();
      await page.waitForTimeout(500);
      const afterZoom = await canvas.screenshot({ path: `${OUT_DIR}/globe-after-zoom.png` });
      results.zoomChangedView = !afterDrag.equals(afterZoom);
    }
    await shot.context.close();
  }
  results.terminatorMovesWithUtc = new Set(sizes).size === sizes.length;
  console.log(JSON.stringify(results, null, 2));
  await browser.close();
  process.exit(0);
}

const browser = await chromium.launch({ executablePath: CHROME, args: ["--no-sandbox"] });
for (const scene of SCENES) {
  if (ONLY && !ONLY.includes(scene.name)) continue;
  const context = await newContext(browser, scene);
  const page = await context.newPage();
  page.on("pageerror", (error) => console.log(`[pageerror ${scene.name}]`, error.message));
  await page.goto(`${BASE_URL}${scene.path}`, { waitUntil: "load" });
  await page.addStyleTag({ content: "nextjs-portal{display:none !important}" });
  await page.waitForTimeout(3500);
  if (scene.click) {
    await page.locator(scene.click).first().scrollIntoViewIfNeeded();
    await page.locator(scene.click).first().click();
    await page.waitForTimeout(500);
  }
  await page.screenshot({ path: `${OUT_DIR}/${scene.name}.png`, fullPage: Boolean(scene.full) });
  if (process.env.EVAL) console.log(scene.name, JSON.stringify(await page.evaluate(process.env.EVAL)));
  if (process.env.MEASURE === "1") {
    const fit = await page.evaluate(() => {
      const doc = document.scrollingElement;
      const main = document.querySelector("[data-testid=app-main]");
      const tiny = new Map();
      const clipped = [];
      for (const el of main ? main.querySelectorAll("*") : []) {
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) continue;
        const hasText = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length > 1);
        if (hasText) {
          const size = parseFloat(getComputedStyle(el).fontSize);
          if (size < 11 && !el.closest("svg")) tiny.set(`${el.tagName.toLowerCase()}.${String(el.className).split(" ")[0]}`, size);
        }
        const cs = getComputedStyle(el);
        if ((cs.overflowY === "hidden" || cs.overflowY === "auto" || cs.overflowY === "scroll") && el.scrollHeight > el.clientHeight + 2 && el.closest(".pw-card")) clipped.push(el.closest("[data-testid]")?.getAttribute("data-testid") ?? el.className.toString().slice(0, 40));
      }
      const hOverflow = [...document.querySelectorAll("body *")].filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.right > innerWidth + 1 && !el.closest("[aria-hidden=true]") && getComputedStyle(el).position !== "fixed"; }).slice(0, 5).map((el) => `${el.tagName.toLowerCase()}[${el.getAttribute("data-testid") ?? String(el.className).slice(0, 30)}]`);
      return {
        viewport: [innerWidth, innerHeight],
        dir: document.documentElement.dir, lang: document.documentElement.lang,
        pageHeight: doc.scrollHeight,
        horizontalScroll: doc.scrollWidth - doc.clientWidth,
        tinyText: Object.fromEntries(tiny),
        clippedInsideCards: [...new Set(clipped)],
        overflowingRight: hOverflow,
      };
    });
    console.log(scene.name, JSON.stringify(fit));
  }
  if (scene.audit) auditRows.push({ theme: scene.theme, mode: scene.mode, ...(await contrastAudit(page)) });
  console.log("captured", scene.name);
  await context.close();
}
await browser.close();
if (AUDIT) {
  writeFileSync(`${OUT_DIR}/theme-audit.json`, JSON.stringify(auditRows, null, 2));
  for (const row of auditRows) console.log(row.theme.padEnd(24), row.mode.padEnd(6), JSON.stringify({ ...row, theme: undefined, mode: undefined }));
}
