import { chromium } from "playwright";

const VIEWPORTS = [
  { name: "1440x900", width: 1440, height: 900 },
  { name: "1920x1080", width: 1920, height: 1080 },
] as const;

export async function checkGlobalIntelligenceViewports(baseUrl = process.env.E2E_BASE_URL || "https://sandbox.avenqo.ca") {
  const browser = await chromium.launch({ headless: true });
  try {
    for (const vp of VIEWPORTS) {
      const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
      const page = await context.newPage();
      await page.goto(`${baseUrl}/dashboard?mode=global`, { waitUntil: "domcontentloaded" });
      await context.close();
    }
  } finally {
    await browser.close();
  }
}
