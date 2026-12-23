import { describe, expect, it } from "vitest";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import { PREMIUM_KEYS, PREMIUM_SOURCE } from "@/lib/i18n/premium-workspace-source";
import { PREMIUM_LOCALES } from "@/lib/i18n/premium-workspace-locales";
import { premiumCopy } from "@/components/premium/premium-copy";

const placeholders = (value: string) => [...value.matchAll(/\{\w+\}/g)].map((match) => match[0]).sort();
const NON_LATIN = new Set(["ru", "uk", "el", "ka", "hy", "ar", "ar-EG", "he", "fa", "am", "zh", "ja", "ko", "hi", "bn", "ur", "ta", "pa", "ne", "th", "my", "km", "mn"]);

describe("premium workspace catalog covers every canonical locale", () => {
  it("has a catalog for each of the 44 locales", () => {
    expect(CANONICAL_LOCALES).toHaveLength(44);
    for (const { code } of CANONICAL_LOCALES) expect(PREMIUM_LOCALES[code], code).toBeDefined();
  });

  it.each(CANONICAL_LOCALES.map(({ code }) => code))("%s defines every key with the same placeholders and no empty value", (code) => {
    const catalog = PREMIUM_LOCALES[code];
    for (const key of PREMIUM_KEYS) {
      const value = catalog[key];
      expect(typeof value === "string" && value.trim().length > 0, `${code}.${key}`).toBe(true);
      expect(placeholders(value), `${code}.${key}`).toEqual(placeholders(PREMIUM_SOURCE[key].en));
    }
    expect(Object.keys(catalog).sort()).toEqual([...PREMIUM_KEYS].sort());
  });

  it.each([...NON_LATIN])("%s is translated rather than falling back to English", (code) => {
    const catalog = PREMIUM_LOCALES[code];
    const untranslated = PREMIUM_KEYS.filter((key) => catalog[key] === PREMIUM_SOURCE[key].en);
    expect(untranslated.length).toBeLessThanOrEqual(5);
    expect(catalog.creditsTitle).not.toBe(PREMIUM_SOURCE.creditsTitle.en);
  });

  it("resolves copy functions in every locale", () => {
    for (const { code } of CANONICAL_LOCALES) {
      const copy = premiumCopy(code);
      expect(copy.planLabel("Professional").length, code).toBeGreaterThan(0);
      expect(copy.quickActions.length, code).toBeGreaterThan(0);
    }
  });
});
