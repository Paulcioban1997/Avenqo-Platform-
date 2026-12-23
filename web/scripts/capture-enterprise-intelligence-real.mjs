// Captures the Enterprise Intelligence module against a REAL local backend (no API mocking).
// The backend must be a local development instance seeded by scripts/lib/seed-real-backend.py, which writes the
// session file read below. Every screenshot is therefore rendered from data computed by the real FastAPI services.
//
// Usage:
//   BASE_URL=http://localhost:3100 API_URL=http://127.0.0.1:8000 SESSION=/tmp/ei-session.json OUT_DIR=/tmp/ei-real \
//   THEMES=all|id1,id2 VIEWPORTS=desktop,tablet,mobile TABS=overview,sector,... LOCALE=fr node scripts/capture-enterprise-intelligence-real.mjs
import { mkdirSync, readFileSync } from "fs";
import { resolve } from "path";
import { chromium } from "playwright";
import { refreshSession } from "./lib/real-session.mjs";

const BASE_URL = process.env.BASE_URL || "http://localhost:3100";
const API_URL = process.env.API_URL || "http://127.0.0.1:8000";
const SESSION = process.env.SESSION || "/tmp/ei-session.json";
const OUT_DIR = process.env.OUT_DIR || resolve("capture-ei-real");
const LOCALE = process.env.LOCALE || "fr";
const MODE = process.env.MODE || "";
if (/avenqo\.ca|railway\.app|vercel\.app/.test(API_URL)) throw new Error("Refusing to capture against a deployed environment.");
mkdirSync(OUT_DIR, { recursive: true });

let session = await refreshSession(API_URL, SESSION);
const catalogSource = readFileSync(resolve("src/lib/themes/theme-catalog.ts"), "utf8");
const catalog = [...catalogSource.matchAll(/id: "([a-z0-9_]+)",\s+number: (\d+),\s+name: "([^"]+)",[\s\S]*?mode: "(dark|light)"/g)].map((m) => ({ id: m[1], number: Number(m[2]), name: m[3], mode: m[4] }));
if (catalog.length !== 30) throw new Error(`Expected 30 themes in the catalog, found ${catalog.length}`);

const themeFilter = process.env.THEMES || "avenqo_obsidian";
const themes = themeFilter === "all" ? catalog : catalog.filter((t) => themeFilter.split(",").includes(t.id));
const ALL_VIEWPORTS = {
  desktop: { name: "desktop-1440x810", width: 1440, height: 810 },
  laptop: { name: "desktop-1024x576", width: 1024, height: 576 },
  tablet: { name: "tablet-820x1180", width: 820, height: 1180 },
  mobile: { name: "mobile-390x844", width: 390, height: 844, dpr: 2 },
};
const viewports = (process.env.VIEWPORTS || "desktop,tablet,mobile").split(",").map((v) => ALL_VIEWPORTS[v]);
const TAB_PATHS = { overview: "", sector: "?tab=sector", forecasts: "?tab=forecasts", anomalies: "?tab=anomalies", recommendations: "?tab=recommendations" };
const tabs = (process.env.TABS || "overview,sector,forecasts,anomalies,recommendations").split(",");

async function setTheme(themeId) {
  const response = await fetch(`${API_URL}/api/v1/theme-preferences`, {
    method: "PUT",
    headers: { "content-type": "application/json", authorization: `Bearer ${session.cookies.avenqo_access_token}` },
    body: JSON.stringify({ theme_id: themeId }),
  });
  if (!response.ok) throw new Error(`theme ${themeId}: ${response.status} ${await response.text()}`);
}

const failures = [];
const report = [];
const browser = await chromium.launch({ headless: true });
try {
  for (const theme of themes) {
    session = await refreshSession(API_URL, SESSION);
    await setTheme(theme.id);
    for (const viewport of viewports) {
      const context = await browser.newContext({ viewport: { width: viewport.width, height: viewport.height }, deviceScaleFactor: viewport.dpr ?? 1, hasTouch: viewport.width < 1024 });
      await context.addCookies(Object.entries(session.cookies).map(([name, value]) => ({ name, value: String(value), url: BASE_URL })).concat([{ name: "avenqo-locale", value: LOCALE, url: BASE_URL }]));
      await context.addInitScript(([locale, mode]) => {
        window.localStorage.setItem("avenqo-locale", locale);
        window.sessionStorage.setItem("avenqo-locale-explicit", "1");
        if (mode) window.localStorage.setItem("avenqo_theme_mode", mode);
      }, [LOCALE, MODE]);
      const page = await context.newPage();
      page.on("pageerror", (error) => failures.push(`${theme.id} ${viewport.name}: pageerror ${error.message}`));
      for (const tab of tabs) {
        await page.goto(`${BASE_URL}/enterprise-intelligence${TAB_PATHS[tab]}`, { waitUntil: "domcontentloaded" });
        await page.waitForLoadState("networkidle").catch(() => {});
        try {
          await page.waitForSelector("[data-testid='enterprise-intelligence']", { timeout: 45000 });
        } catch {
          failures.push(`${theme.id} ${viewport.name} ${tab}: page did not render (${page.url()})`);
          continue;
        }
        await page.waitForTimeout(1600);
        const metrics = await page.evaluate(() => {
          const root = document.querySelector(".ei-root");
          const doc = document.documentElement;
          const overflowX = doc.scrollWidth - doc.clientWidth;
          let smallest = 99;
          let smallText = 0;
          let clipped = 0;
          const offenders = [];
          const clippedCards = [];
          const walker = document.createTreeWalker(root ?? document.body, NodeFilter.SHOW_TEXT);
          while (walker.nextNode()) {
            const node = walker.currentNode;
            if (!node.textContent || !node.textContent.trim()) continue;
            const el = node.parentElement;
            if (!el || el.closest("svg")) continue;
            const style = getComputedStyle(el);
            if (style.visibility === "hidden" || style.display === "none") continue;
            const rect = el.getBoundingClientRect();
            if (rect.width === 0 || rect.height === 0) continue;
            const size = parseFloat(style.fontSize);
            smallest = Math.min(smallest, size);
            if (size < 11) {
              smallText += 1;
              if (offenders.length < 4) offenders.push(`${el.tagName.toLowerCase()}.${String(el.className).slice(0, 40)}:${size}px:${node.textContent.trim().slice(0, 18)}`);
            }
          }
          root?.querySelectorAll(".ei-card").forEach((card) => {
            const rect = card.getBoundingClientRect();
            if (rect.right > window.innerWidth + 1 || rect.left < -1) clipped += 1;
            if (card.scrollWidth - card.clientWidth > 1) {
              clipped += 1;
              clippedCards.push(`${card.getAttribute("data-testid") ?? card.className.slice(0, 40)}:${card.scrollWidth}>${card.clientWidth}`);
            }
          });
          const bg = getComputedStyle(root ?? document.body).backgroundColor;
          const text = getComputedStyle(root ?? document.body).color;
          return { offenders, clippedCards, overflowX, smallest, smallText, clipped, bg, text, themeAttr: document.documentElement.getAttribute("data-premium-theme") };
        });
        const name = `${tab}__${viewport.name}__${theme.number.toString().padStart(2, "0")}-${theme.id}__${LOCALE}`;
        report.push({ theme: theme.id, mode: theme.mode, viewport: viewport.name, tab, ...metrics });
        if (metrics.overflowX > 1) failures.push(`${name}: horizontal overflow ${metrics.overflowX}px`);
        if (metrics.smallText > 0) failures.push(`${name}: ${metrics.smallText} text node(s) below 11px (smallest ${metrics.smallest}px) ${metrics.offenders.join(" | ")}`);
        if (metrics.clipped > 0) failures.push(`${name}: ${metrics.clipped} clipped card(s) ${metrics.clippedCards.join(" | ")}`);
        const fullPage = viewport.width < 1024 || process.env.FULL_PAGE === "1";
        if (fullPage) {
          // Fixed chrome (bottom navigation, floating assistant button) would otherwise be repeated in the middle of the stitched page.
          await page.evaluate(() => {
            document.querySelectorAll("body *").forEach((node) => {
              const el = node;
              if (getComputedStyle(el).position === "fixed" && el.getBoundingClientRect().top > 120) el.setAttribute("data-capture-hidden", "1");
            });
            const style = document.createElement("style");
            style.id = "capture-hide-fixed";
            style.textContent = "[data-capture-hidden='1'] { visibility: hidden !important; }";
            document.head.appendChild(style);
          });
        }
        await page.screenshot({ path: resolve(OUT_DIR, `${name}.png`), fullPage });
        if (fullPage) await page.evaluate(() => document.getElementById("capture-hide-fixed")?.remove());
      }
      await context.close();
    }
  }
} finally {
  await browser.close();
}
const summaryPath = resolve(OUT_DIR, `report-${LOCALE}.json`);
await import("fs").then((fs) => fs.writeFileSync(summaryPath, JSON.stringify({ failures, report }, null, 1)));
if (failures.length) {
  console.log(failures.join("\n"));
  process.exitCode = 1;
} else {
  console.log(`capture ok (${report.length} screens)`);
}
