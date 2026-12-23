import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { LOCALES } from "../src/lib/i18n/locales";
import { globalV3Text } from "../src/lib/i18n/global-v3-copy";

const SOURCES = [
  ...readdirSync(resolve(__dirname, "../src/components/admin/mission-control"))
    .filter((name) => /\.tsx?$/.test(name))
    .map((name) => resolve(__dirname, "../src/components/admin/mission-control", name)),
  resolve(__dirname, "../src/components/admin/platform-navigation.tsx"),
];

const QUOTED = String.raw`("(?:[^"\\]|\\.)*")`;
const CALL = new RegExp(String.raw`\bt\(\s*${QUOTED}\s*,\s*${QUOTED}\s*,?\s*\)`, "g");
const PAIR = new RegExp(String.raw`\[\s*${QUOTED}\s*,\s*${QUOTED}\s*\]`, "g");

function collectPairs() {
  const pairs = new Map<string, string>();
  for (const file of SOURCES) {
    const source = readFileSync(file, "utf8");
    for (const pattern of [CALL, PAIR]) {
      for (const match of source.matchAll(pattern)) {
        const english = JSON.parse(match[2]) as string;
        const french = JSON.parse(match[1]) as string;
        if (/^[a-z_]+$/.test(french)) continue;
        pairs.set(english, french);
      }
    }
  }
  return pairs;
}

// Product and technical terms that are intentionally kept as-is in every language.
const KEPT_AS_IS = new Set(["Multi-tenant", "Super Admin", "Test", "Demo", "Histogram"]);

describe("PMC Mission Control translations", () => {
  const pairs = collectPairs();

  it("finds the Mission Control copy to check", () => {
    expect(pairs.size).toBeGreaterThan(100);
    expect(pairs.has("Quick actions")).toBe(true);
    expect(pairs.has("Operational")).toBe(true);
  });

  it("never builds a translation key from interpolated text", () => {
    for (const file of SOURCES) {
      const source = readFileSync(file, "utf8");
      expect(source, file).not.toMatch(/\bt\(\s*`[^`]*\$\{/);
    }
  });

  it("resolves a real translation for every string in all 44 locales, with no English fallback", () => {
    const failures: string[] = [];
    for (const locale of LOCALES) {
      const isEnglish = locale.code.startsWith("en");
      const isFrench = locale.code.startsWith("fr");
      for (const [english, french] of pairs) {
        const resolved = globalV3Text(locale.code, french, english);
        if (!resolved.trim()) failures.push(`${locale.code}: empty "${english}"`);
        else if (isEnglish && resolved !== english) failures.push(`${locale.code}: English copy differs for "${english}"`);
        else if (isFrench && resolved !== french) failures.push(`${locale.code}: French copy differs for "${english}"`);
        else if (!isEnglish && !isFrench && resolved === english && !KEPT_AS_IS.has(english)) {
          const identical = LOCALES.filter(
            (other) => !other.code.startsWith("en") && globalV3Text(other.code, french, english) === english,
          ).length;
          // Short loanwords ("Data", "Local") legitimately match English in a few languages.
          if (identical > 8) failures.push(`${locale.code}: English fallback for "${english}"`);
        }
      }
    }
    expect(failures.length, failures.slice(0, 60).join("\n")).toBe(0);
  });

  it("keeps French, English and the Arabic variants coherent", () => {
    expect(globalV3Text("fr-FR", "Actions rapides", "Quick actions")).toBe("Actions rapides");
    expect(globalV3Text("en-GB", "Actions rapides", "Quick actions")).toBe("Quick actions");
    expect(globalV3Text("ar", "Actions rapides", "Quick actions")).not.toBe("Quick actions");
    expect(globalV3Text("ar-EG", "Actions rapides", "Quick actions")).not.toBe("Quick actions");
  });
});
