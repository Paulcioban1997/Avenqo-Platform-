// Records a walkthrough of Enterprise Intelligence against a REAL local backend (seeded by scripts/lib/seed-real-backend.py).
// No API mocking. The assistant prompt is not clicked because it would call the real AI provider.
// Usage: BASE_URL=http://localhost:3100 API_URL=http://127.0.0.1:8000 SESSION=/tmp/ei-session.json VIDEO_DIR=/tmp/ei-video-real node scripts/record-enterprise-intelligence-demo-real.mjs
import { copyFileSync, mkdirSync, readFileSync, readdirSync } from "fs";
import { resolve } from "path";
import { chromium } from "playwright";
import { refreshSession } from "./lib/real-session.mjs";

const BASE_URL = process.env.BASE_URL || "http://localhost:3100";
const API_URL = process.env.API_URL || "http://127.0.0.1:8000";
const SESSION = process.env.SESSION || "/tmp/ei-session.json";
const VIDEO_DIR = process.env.VIDEO_DIR || resolve("capture-ei-video-real");
const OUT_FILE = process.env.OUT_FILE || resolve(VIDEO_DIR, "enterprise-intelligence-real-backend-demo.webm");
if (/avenqo\.ca|railway\.app|vercel\.app/.test(API_URL)) throw new Error("Refusing to record against a deployed environment.");
mkdirSync(VIDEO_DIR, { recursive: true });
const session = await refreshSession(API_URL, SESSION);

await fetch(`${API_URL}/api/v1/theme-preferences`, {
  method: "PUT",
  headers: { "content-type": "application/json", authorization: `Bearer ${session.cookies.avenqo_access_token}` },
  body: JSON.stringify({ theme_id: process.env.THEME_ID || "avenqo_obsidian" }),
});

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

const browser = await chromium.launch({ headless: true });
const size = { width: 1440, height: 810 };
const context = await browser.newContext({ viewport: size, recordVideo: { dir: VIDEO_DIR, size } });
await context.addCookies(Object.entries(session.cookies).map(([name, value]) => ({ name, value: String(value), url: BASE_URL })).concat([{ name: "avenqo-locale", value: "fr", url: BASE_URL }]));
await context.addInitScript(() => {
  window.localStorage.setItem("avenqo-locale", "fr");
  window.sessionStorage.setItem("avenqo-locale-explicit", "1");
});
await context.addInitScript(CURSOR_SCRIPT);
const page = await context.newPage();
const click = async (locator) => {
  await locator.scrollIntoViewIfNeeded();
  await locator.hover();
  await page.waitForTimeout(450);
  await locator.click();
  await page.waitForTimeout(1500);
};
await page.goto(`${BASE_URL}/enterprise-intelligence`, { waitUntil: "domcontentloaded" });
await page.waitForSelector("[data-testid='enterprise-intelligence']");
await page.waitForTimeout(3200);
await page.mouse.wheel(0, 700);
await page.waitForTimeout(1500);
await page.mouse.wheel(0, 900);
await page.waitForTimeout(1500);
await page.mouse.wheel(0, -2000);
await page.waitForTimeout(800);
for (const tab of ["sector", "forecasts", "anomalies", "recommendations", "overview"]) {
  await click(page.locator(`#ei-tab-${tab}`));
}
await click(page.locator("#ei-tab-forecasts"));
await click(page.getByRole("button", { name: "90 jours" }).first());
await click(page.getByRole("button", { name: "7 jours" }).first());
await page.waitForTimeout(1200);
await context.close();
await browser.close();
const files = readdirSync(VIDEO_DIR).filter((f) => f.endsWith(".webm") && f !== OUT_FILE.split("/").pop());
if (files.length) copyFileSync(resolve(VIDEO_DIR, files[files.length - 1]), OUT_FILE);
console.log("video", OUT_FILE);
