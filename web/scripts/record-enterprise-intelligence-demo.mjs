// Records a short walkthrough of the Enterprise Intelligence module against fixture API responses (test data only).
// Usage: BASE_URL=http://localhost:3100 VIDEO_DIR=/tmp/ei-video node scripts/record-enterprise-intelligence-demo.mjs
import { mkdirSync, readdirSync, copyFileSync } from "fs";
import { resolve } from "path";
import { launch, newFixtureContext } from "./lib/ei-fixtures.mjs";

const BASE_URL = process.env.BASE_URL || "http://localhost:3100";
const VIDEO_DIR = process.env.VIDEO_DIR || resolve("capture-ei-video");
const OUT_FILE = process.env.OUT_FILE || resolve(VIDEO_DIR, "enterprise-intelligence-demo.webm");
mkdirSync(VIDEO_DIR, { recursive: true });

const CURSOR_SCRIPT = `
(() => {
  const dot = document.createElement("div");
  dot.style.cssText = "position:fixed;z-index:2147483647;width:18px;height:18px;margin:-9px 0 0 -9px;border-radius:50%;background:rgba(255,255,255,.85);border:2px solid #0076ff;box-shadow:0 0 12px #00d4ff;pointer-events:none;transition:transform .08s";
  document.addEventListener("DOMContentLoaded", () => document.body.appendChild(dot));
  document.addEventListener("mousemove", (e) => { dot.style.left = e.clientX + "px"; dot.style.top = e.clientY + "px"; }, true);
  document.addEventListener("mousedown", () => { dot.style.transform = "scale(.7)"; }, true);
  document.addEventListener("mouseup", () => { dot.style.transform = "scale(1)"; }, true);
})();
`;

const browser = await launch();
const context = await newFixtureContext(browser, BASE_URL, { width: 1440, height: 810, locale: "fr", theme: "cosmic", mode: "dark", video: VIDEO_DIR });
await context.addInitScript(CURSOR_SCRIPT);
const page = await context.newPage();
const click = async (locator) => {
  await locator.scrollIntoViewIfNeeded();
  await locator.hover();
  await page.waitForTimeout(450);
  await locator.click();
  await page.waitForTimeout(1300);
};
await page.goto(`${BASE_URL}/enterprise-intelligence`, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(2800);
for (const tab of ["sector", "forecasts", "anomalies", "recommendations", "overview"]) {
  await click(page.locator(`#ei-tab-${tab}`));
}
await click(page.getByRole("button", { name: "90 jours" }).first());
await click(page.locator("[data-testid=ei-prompts] button").first());
await page.waitForTimeout(2000);
await context.close();
await browser.close();
const files = readdirSync(VIDEO_DIR).filter((f) => f.endsWith(".webm") && f !== "enterprise-intelligence-demo.webm");
if (files.length) copyFileSync(resolve(VIDEO_DIR, files[files.length - 1]), OUT_FILE);
console.log("video", OUT_FILE);
