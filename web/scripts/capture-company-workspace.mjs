// Visual validation of the company workspace against the founder mockup.
// Usage: BASE_URL=http://localhost:3100 OUT_DIR=/tmp/shots node scripts/capture-company-workspace.mjs [label]
// Every /api/v1 request is answered by scripts/visual/company-fixtures.mjs (clearly identified test data).
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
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

async function newContext(browser, { width, height, locale = "fr", theme = "avenqo_obsidian", mode = "dark", empty = false, plan = "professional", video = "" }) {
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
    return route.fulfill(apiResponse(url.pathname, { theme, plan, empty }));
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

const browser = await chromium.launch({ executablePath: CHROME, args: ["--no-sandbox"] });
for (const scene of SCENES) {
  if (ONLY && !ONLY.includes(scene.name)) continue;
  const context = await newContext(browser, scene);
  const page = await context.newPage();
  page.on("pageerror", (error) => console.log(`[pageerror ${scene.name}]`, error.message));
  await page.goto(`${BASE_URL}${scene.path}`, { waitUntil: "load" });
  await page.addStyleTag({ content: "nextjs-portal{display:none !important}" });
  await page.waitForTimeout(3500);
  await page.screenshot({ path: `${OUT_DIR}/${scene.name}.png`, fullPage: Boolean(scene.full) });
  console.log("captured", scene.name);
  await context.close();
}
await browser.close();
