import { describe, expect, it } from "vitest";
import { LOCALES } from "../src/lib/i18n/locales";
import { internationalSelectorCopy } from "../src/lib/i18n/international-selector-copy";

describe("international selector UI translations", () => {
  it("covers all 44 canonical locales without English fallback", () => {
    expect(LOCALES).toHaveLength(44);
    const english = internationalSelectorCopy("en");
    for (const locale of LOCALES) {
      const labels = internationalSelectorCopy(locale.code);
      expect(labels).toHaveLength(6);
      expect(labels.every((label) => label.trim().length > 0)).toBe(true);
      if (!locale.code.startsWith("en")) expect(labels).not.toBe(english);
    }
  });

  it("keeps country and language controls distinct in Turkish and Romanian", () => {
    expect(internationalSelectorCopy("tr").slice(0, 2)).toEqual(["Ülkeler ve bölgeler", "Diller"]);
    expect(internationalSelectorCopy("ro").slice(0, 2)).toEqual(["Țări și teritorii", "Limbi"]);
    expect(internationalSelectorCopy("ar-EG")).toBe(internationalSelectorCopy("ar"));
    expect(internationalSelectorCopy("fr-FR")).toBe(internationalSelectorCopy("fr"));
    expect(internationalSelectorCopy("en-GB")).toBe(internationalSelectorCopy("en"));
  });
});
