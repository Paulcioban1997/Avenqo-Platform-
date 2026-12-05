import { afterEach, describe, expect, it, vi } from "vitest";
import { GET } from "../src/app/api/health/route";

describe("Render health endpoint", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("reports the deployed Render commit without caching", async () => {
    vi.stubEnv("RENDER_GIT_COMMIT", "abc123");
    vi.stubEnv("AVENQO_ENVIRONMENT", "sandbox");

    const response = GET();
    expect(response.headers.get("cache-control")).toBe("no-store");
    await expect(response.json()).resolves.toEqual({
      status: "healthy",
      application: "Avenqo Web",
      environment: "sandbox",
      git_sha: "abc123",
    });
  });
});
