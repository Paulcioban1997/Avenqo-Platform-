// Recorded walkthrough on the REAL local stack (not Sandbox): company workspace data modes, module pages, PMC Mission Control.
// Usage: BASE_URL=http://127.0.0.1:3100 API_URL=http://127.0.0.1:8100/api/v1 SEED_PASSWORD=... VIDEO_DIR=/tmp/video-scratch node scripts/record-final-validation-walkthrough.mjs
import { chromium } from "playwright";
import { mkdirSync, readFileSync, copyFileSync } from "node:fs";
import { resolve } from "node:path";

const BASE_URL = process.env.BASE_URL || "http://127.0.0.1:3100";
const API_URL = process.env.API_URL || "http://127.0.0.1:8100/api/v1";
const PASSWORD = process.env.SEED_PASSWORD;
const SEED = JSON.parse(readFileSync(process.env.SEED_OUT || "/tmp/stack/seed-output.json", "utf8"));
const VIDEO_DIR = resolve(process.env.VIDEO_DIR || "/tmp/video-scratch");
const OUT = process.env.VIDEO_OUT;
const VIEWPORT = { width: 1280, height: 720 };
if (!/^https?:\/\/(127\.0\.0\.1|localhost)/.test(BASE_URL) || !PASSWORD) {
  console.error("REFUSED: BASE_URL must be local and SEED_PASSWORD set");
  process.exit(2);
}
mkdirSync(VIDEO_DIR, { recursive: true });

async function login(email) {
  const response = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password: PASSWORD }),
  });
  if (!response.ok) throw new Error(`login -> ${response.status}`);
  return (await response.json()).access_token;
}

const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || "/usr/local/bin/google-chrome", args: ["--no-sandbox"] });
const context = await browser.newContext({ viewport: VIEWPORT, colorScheme: "dark", recordVideo: { dir: VIDEO_DIR, size: VIEWPORT } });
await context.addInitScript(() => {
  window.localStorage.setItem("avenqo-locale", "fr");
  window.sessionStorage.setItem("avenqo-locale-explicit", "1");
  const install = () => {
    if (document.getElementById("pw-cursor")) return;
    const dot = document.createElement("div");
    dot.id = "pw-cursor";
    dot.style.cssText = "position:fixed;left:0;top:0;width:18px;height:18px;margin:-9px 0 0 -9px;border-radius:50%;background:rgba(255,213,74,.85);border:2px solid #111;z-index:2147483647;pointer-events:none;transition:transform .05s";
    const tag = document.createElement("div");
    tag.textContent = "LOCAL real stack (Postgres + FastAPI), NOT Sandbox";
    tag.style.cssText = "position:fixed;left:8px;bottom:8px;z-index:2147483647;background:#111;color:#ffd54a;font:600 11px monospace;padding:4px 8px;border:1px solid #ffd54a;border-radius:6px;pointer-events:none";
    document.body.append(dot, tag);
    window.addEventListener("mousemove", (event) => { dot.style.transform = `translate(${event.clientX}px, ${event.clientY}px)`; dot.style.left = "0"; });
  };
  document.addEventListener("DOMContentLoaded", install);
  new MutationObserver(install).observe(document, { childList: true, subtree: true });
});

const log = [];
async function setToken(email) {
  const token = await login(email);
  await context.clearCookies();
  await context.addCookies([
    { name: "avenqo_access_token", value: token, url: BASE_URL },
    { name: "avenqo-locale", value: "fr", url: BASE_URL },
  ]);
}

async function hoverClick(page, locator, label) {
  const target = locator.first();
  await target.waitFor({ state: "visible", timeout: 15000 });
  const box = await target.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 25 });
  await page.waitForTimeout(400);
  await target.click();
  log.push(`clicked ${label}`);
  await page.waitForTimeout(1500);
}

const page = await context.newPage();
await setToken(SEED.superstore.email);
await page.goto(`${BASE_URL}/dashboard?mode=history`, { waitUntil: "domcontentloaded" });
await page.waitForLoadState("networkidle", { timeout: 25000 }).catch(() => {});
await page.waitForTimeout(1500);
for (const label of ["Données globales", "Données en temps réel", "Données historiques"]) {
  await hoverClick(page, page.getByRole("tab", { name: label }).or(page.getByRole("button", { name: label })).or(page.getByText(label, { exact: true })), label);
}
for (const [path, name] of [["/crm", "CRM"], ["/accounting", "Comptabilité"], ["/hr", "RH"], ["/marketing", "Marketing"]]) {
  await page.mouse.move(640, 360, { steps: 15 });
  await page.goto(`${BASE_URL}${path}`, { waitUntil: "domcontentloaded" });
  await page.waitForLoadState("networkidle", { timeout: 20000 }).catch(() => {});
  await page.waitForTimeout(1800);
  log.push(`visited ${name}`);
}
await setToken(SEED.platform.email);
await page.goto(`${BASE_URL}/dashboard`, { waitUntil: "domcontentloaded" });
await page.waitForLoadState("networkidle", { timeout: 25000 }).catch(() => {});
await page.mouse.move(400, 300, { steps: 20 });
await page.mouse.wheel(0, 700);
await page.waitForTimeout(2500);
log.push("visited PMC Mission Control");

const videoPath = await page.video().path();
await context.close();
await browser.close();
if (OUT) copyFileSync(videoPath, OUT);
console.log(JSON.stringify({ videoPath, log }, null, 2));
