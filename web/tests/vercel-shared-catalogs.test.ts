import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const repoRoot = resolve(__dirname, "../..");
const catalogs = [
  "shared/occupations/occupation_display.json",
  "shared/locales/canonical_locales.json",
  "shared/locales/global_v3.json",
] as const;

function vercelIgnoreEntries(): string[] {
  return readFileSync(resolve(repoRoot, ".vercelignore"), "utf8")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !line.startsWith("#"));
}

function ignoredByVercel(relativePath: string, entries: string[]): boolean {
  const normalized = relativePath.replace(/\\/g, "/");
  return entries.some((entry) => {
    const pattern = entry.replace(/\\/g, "/");
    if (pattern === "/shared" || pattern === "shared" || pattern === "/shared/") {
      return normalized === "shared" || normalized.startsWith("shared/");
    }
    if (pattern.endsWith("/")) {
      const prefix = pattern.replace(/^\//, "").replace(/\/$/, "");
      return normalized === prefix || normalized.startsWith(`${prefix}/`);
    }
    if (pattern.startsWith("/") && !pattern.includes("*")) {
      const exact = pattern.slice(1);
      return normalized === exact || normalized.startsWith(`${exact}/`);
    }
    return false;
  });
}

describe("Vercel web shared catalogs", () => {
  it("keeps the JSON catalogs imported by Next.js typechecking", () => {
    const entries = vercelIgnoreEntries();
    expect(entries).not.toContain("/shared");
    expect(entries).not.toContain("shared");

    for (const catalog of catalogs) {
      const absolute = resolve(repoRoot, catalog);
      expect(existsSync(absolute), catalog).toBe(true);
      expect(ignoredByVercel(catalog, entries), catalog).toBe(false);
    }

    const occupationTest = readFileSync(resolve(__dirname, "occupation-display.test.ts"), "utf8");
    expect(occupationTest).toContain('../../shared/occupations/occupation_display.json');
    expect(occupationTest).toContain('../../shared/locales/canonical_locales.json');
  });
});
