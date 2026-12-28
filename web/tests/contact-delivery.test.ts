import { afterEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import { POST } from "@/app/api/contact/route";

const payload = { name: "QA user", email: "qa@example.test", company: "QA company", need: "enterprise", message: "Test", billingPeriod: "year" };
const request = (data: unknown = payload) => new NextRequest("http://localhost/api/contact", { method: "POST", body: JSON.stringify(data) });
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });
describe("commercial lead delivery (mocked)", () => {
  it("never reports success without a configured delivery provider", async () => {
    vi.stubEnv("RESEND_API_KEY", ""); vi.stubEnv("EMAIL_API_KEY", "");
    const send = vi.fn(); vi.stubGlobal("fetch", send);
    expect((await POST(request())).status).toBe(503);
    expect(send).not.toHaveBeenCalled();
  });
  it("rejects invalid billing intervals", async () => {
    expect((await POST(request({ ...payload, billingPeriod: "invalid" }))).status).toBe(400);
  });
  it("never reports success when delivery is rejected", async () => {
    vi.stubEnv("RESEND_API_KEY", "test-only");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 403 })));
    expect((await POST(request())).status).toBe(502);
  });
  it("reports accepted delivery and preserves the billing period", async () => {
    vi.stubEnv("RESEND_API_KEY", "test-only");
    const send = vi.fn().mockResolvedValue(new Response('{"id":"mock"}', { status: 200 }));
    vi.stubGlobal("fetch", send);
    const response = await POST(request());
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ success: true });
    expect(JSON.parse(send.mock.calls[0][1].body).text).toContain("Période souhaitée: year");
  });
});
