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

  it("falls back to VERCEL_GIT_COMMIT_SHA when RENDER_GIT_COMMIT is absent", async () => {
    vi.stubEnv("RENDER_GIT_COMMIT", "");
    delete process.env.RENDER_GIT_COMMIT;
    vi.stubEnv("VERCEL_GIT_COMMIT_SHA", "vercel-sha-456");
    vi.stubEnv("NEXT_PUBLIC_GIT_SHA", "public-sha-789");

    const response = GET();
    await expect(response.json()).resolves.toMatchObject({ git_sha: "vercel-sha-456" });
  });

  it("falls back to NEXT_PUBLIC_GIT_SHA when Render and Vercel SHAs are absent", async () => {
    delete process.env.RENDER_GIT_COMMIT;
    delete process.env.VERCEL_GIT_COMMIT_SHA;
    vi.stubEnv("NEXT_PUBLIC_GIT_SHA", "public-sha-789");

    const response = GET();
    await expect(response.json()).resolves.toMatchObject({ git_sha: "public-sha-789" });
  });

  it("returns unknown when no commit SHA env var is configured", async () => {
    delete process.env.RENDER_GIT_COMMIT;
    delete process.env.VERCEL_GIT_COMMIT_SHA;
    delete process.env.NEXT_PUBLIC_GIT_SHA;

    const response = GET();
    await expect(response.json()).resolves.toMatchObject({ git_sha: "unknown" });
  });
});
