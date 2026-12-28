import { expect, it } from "vitest";
import { LOCALES } from "@/lib/i18n/locales";
import { simpleFinancesCopy } from "@/lib/i18n/simple-finances-copy";

it("provides the simple finance navigation in all 44 canonical locales", () => {
  expect(LOCALES).toHaveLength(44);
  for (const {code} of LOCALES) {
    const words = simpleFinancesCopy(code);
    expect(words).toHaveLength(6);
    expect(words.every(word => word.trim().length > 0)).toBe(true);
    if (!code.startsWith("fr") && !code.startsWith("en")) {
      expect(words).not.toEqual(simpleFinancesCopy("fr"));
      expect(words).not.toEqual(simpleFinancesCopy("en"));
    }
  }
});
