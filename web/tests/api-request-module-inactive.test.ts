import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiRequestError, apiFetch, isModuleInactiveError } from "@/lib/api-request";

afterEach(() => vi.unstubAllGlobals());

function stubFetch(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
}

describe("module inactive errors", () => {
  it("exposes the backend error code and module on a 403", async () => {
    stubFetch(403, { success: false, error: { code: "module_inactive", message: "Accès non autorisé", details: { module: "hr" } } });
    const error = await apiFetch("/api/v1/hr/overview").catch((e) => e);
    expect(error).toBeInstanceOf(ApiRequestError);
    expect(error.status).toBe(403);
    expect(error.code).toBe("module_inactive");
    expect(error.module).toBe("hr");
    expect(isModuleInactiveError(error, "hr")).toBe(true);
    expect(isModuleInactiveError(error, "marketing")).toBe(false);
  });

  it("recognises the marketing entitlement code", async () => {
    stubFetch(403, { error: { code: "MODULE_NOT_ENTITLED", details: { module: "marketing" } } });
    const error = await apiFetch("/api/v1/ads/status").catch((e) => e);
    expect(isModuleInactiveError(error, "marketing")).toBe(true);
  });

  it("does not treat a plain permission 403 or other statuses as an inactive module", async () => {
    stubFetch(403, { error: { code: "HTTP_ERROR", message: "Permission insuffisante" } });
    const denied = await apiFetch("/api/v1/hr/overview").catch((e) => e);
    expect(isModuleInactiveError(denied)).toBe(false);
    stubFetch(500, { error: { code: "module_inactive" } });
    const failed = await apiFetch("/api/v1/hr/overview").catch((e) => e);
    expect(isModuleInactiveError(failed)).toBe(false);
    expect(isModuleInactiveError(new Error("x"))).toBe(false);
  });
});
