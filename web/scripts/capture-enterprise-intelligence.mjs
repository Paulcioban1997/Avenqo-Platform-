// Visual validation of the Enterprise Intelligence module against fixture API responses.
// Usage: BASE_URL=http://localhost:3100 OUT_DIR=/tmp/ei SET=before|after node scripts/capture-enterprise-intelligence.mjs
// Every /api/v1 call is answered by scripts/lib/ei-fixtures.mjs (test data only).
import { mkdirSync } from "fs";
import { resolve } from "path";
import { launch, newFixtureContext } from "./lib/ei-fixtures.mjs";

const BASE_URL = process.env.BASE_URL || "http://localhost:3100";
const OUT_DIR = process.env.OUT_DIR || resolve("capture-ei");
const SET = process.env.SET || "after";
const ONLY = process.env.ONLY ? process.env.ONLY.split(",") : null;
mkdirSync(OUT_DIR, { recursive: true });

const BEFORE_PAGES = {
  "retail-forecasts": "/retail/forecasts",
  "retail-anomalies": "/retail/anomalies",
  "retail-recommendations": "/retail/recommendations",
  "dashboard-live": "/dashboard?mode=live",
  "dashboard-global": "/dashboard?mode=global",
};
const AFTER_PAGES = {
  "ei-overview": "/enterprise-intelligence",
  "ei-sector": "/enterprise-intelligence?tab=sector",
  "ei-forecasts": "/enterprise-intelligence?tab=forecasts",
  "ei-anomalies": "/enterprise-intelligence?tab=anomalies",
  "ei-recommendations": "/enterprise-intelligence?tab=recommendations",
};
const PAGES = SET === "before" ? BEFORE_PAGES : AFTER_PAGES;

const VIEWPORTS = [
  { name: "desktop-1440x810", width: 1440, height: 810 },
  { name: "desktop-1024x576", width: 1024, height: 576 },
  { name: "tablet-820x1180", width: 820, height: 1180 },
  { name: "mobile-390x844", width: 390, height: 844, dpr: 2 },
];
const VARIANTS = process.env.VARIANTS
  ? JSON.parse(process.env.VARIANTS)
  : [{ id: "dark-fr", locale: "fr", theme: "cosmic", mode: "dark" }];

const failures = [];
const browser = await launch();
try {
  for (const variant of VARIANTS) {
    for (const viewport of VIEWPORTS) {
      if (process.env.VIEWPORT && viewport.name !== process.env.VIEWPORT) continue;
      const context = await newFixtureContext(browser, BASE_URL, { ...viewport, ...variant, dpr: viewport.dpr ?? 1 });
      const page = await context.newPage();
      page.on("pageerror", (error) => failures.push(`${variant.id} ${viewport.name}: pageerror ${error.message}`));
      for (const [name, path] of Object.entries(PAGES)) {
        if (ONLY && !ONLY.includes(name)) continue;
        await page.goto(`${BASE_URL}${path}`, { waitUntil: "domcontentloaded" });
        await page.waitForLoadState("networkidle").catch(() => {});
        await page.waitForTimeout(1800);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        if (overflow > 1) failures.push(`${variant.id} ${viewport.name} ${name}: horizontal overflow ${overflow}px`);
        await page.screenshot({ path: resolve(OUT_DIR, `${name}__${viewport.name}__${variant.id}.png`), fullPage: viewport.width < 1024 });
      }
      await context.close();
    }
  }
} finally {
  await browser.close();
}
if (failures.length) {
  console.log(failures.join("\n"));
  process.exitCode = 1;
} else {
  console.log("capture ok");
}
