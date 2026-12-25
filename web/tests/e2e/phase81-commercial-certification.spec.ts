import { expect, test } from "@playwright/test";

const SANDBOX_URL = process.env.AVENQO_SANDBOX_URL || "https://sandbox.avenqo.ca";
const PROOF_DIR =
  process.env.PHASE81_PROOF_DIR ||
  "C:/Users/paulm/.gemini/antigravity/brain/7ba8ed64-e9d8-474d-a436-88050c83ab34/scratch/phase81_proofs";

test.describe("AVENQO Phase 8.1 — Public & Authenticated Sandbox Certification", () => {
  test("01. Landing page remains untouched & reachable (HTTP 200)", async ({ page }) => {
    const res = await page.goto(`${SANDBOX_URL}/`, { waitUntil: "domcontentloaded" });
    expect(res?.status()).toBe(200);
    await page.screenshot({ path: `${PROOF_DIR}/01_landing_untouched.png`, fullPage: false });
  });

  test("02. Legacy /retail route redirects cleanly to /enterprise-intelligence", async ({ page }) => {
    await page.goto(`${SANDBOX_URL}/retail`, { waitUntil: "domcontentloaded" });
    expect(page.url()).toContain("/enterprise-intelligence");
  });

  test("03. Worldwide catalog API endpoints respond HTTP 200 publicly", async ({ request }) => {
    const manifest = await request.get(`${SANDBOX_URL}/api/v1/sector-engine/worldwide/manifest`);
    expect(manifest.status()).toBe(200);
    const acts = await request.get(
      `${SANDBOX_URL}/api/v1/sector-engine/worldwide/activities?q=commerce&country=CA&locale=fr&limit=3`,
    );
    expect(acts.status()).toBe(200);
    const data = (await acts.json()) as { items?: unknown[] };
    expect(Array.isArray(data.items) && data.items.length > 0).toBe(true);
  });

  test("04. Unauthenticated access to private endpoints strictly denied (401)", async ({ request }) => {
    for (const ep of [
      "/api/v1/accounting/overview",
      "/api/v1/commercial-receipts/sales",
      "/api/v1/documents/vault/quota",
      "/api/v1/hr/leaves",
      "/api/v1/my-day",
      "/api/v1/billing/trial-lifecycle",
    ]) {
      const r = await request.get(`${SANDBOX_URL}${ep}`);
      expect([401, 403], `Expected 401/403 on ${ep}`).toContain(r.status());
    }
  });
});
