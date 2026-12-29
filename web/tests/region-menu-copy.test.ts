import { describe, expect, it } from "vitest";
import { groupedCountryOptions, countryCurrencyLabel, regionMenuLabel } from "../src/lib/i18n/region-menu-copy";
import { LOCALES, REGIONS } from "../src/lib/i18n/locales";
import { SUPPORTED_COUNTRIES } from "../src/lib/worldwide-location";

describe("international region selector", () => {
  it.each(LOCALES.map(({ code }) => code))("groups all 249 ISO territories once and translates the regional labels in %s", (locale) => {
    const groups = groupedCountryOptions(locale);
    expect(groups).toHaveLength(6);
    expect(groups.map(group => group.key)).toEqual(["americas", "europe", "africa", "asia", "oceania", "antarctica"]);
    const codes = groups.flatMap(group => group.options.map(option => option.code));
    expect(codes).toHaveLength(249);
    expect(new Set(codes)).toEqual(new Set(SUPPORTED_COUNTRIES.map(country => country.code)));
    expect(countryCurrencyLabel(locale)).not.toMatch(/siège social|headquarters/i);
    for (const group of groups) expect(group.label).not.toMatch(/^\d+$/);
    for (const region of REGIONS) expect(regionMenuLabel(region.code, locale)).not.toMatch(/^\d+$/);
  });

  it("preserves actual ISO currency and country membership", () => {
    const groups = groupedCountryOptions("fr");
    for (const [continent, country, currency] of [
      ["americas", "CA", "CAD"], ["americas", "US", "USD"], ["europe", "FR", "EUR"],
      ["europe", "RO", "RON"], ["asia", "TR", "TRY"], ["africa", "MA", "MAD"],
      ["oceania", "NZ", "NZD"], ["antarctica", "AQ", "XXX"],
    ]) {
      expect(groups.find(group => group.key === continent)?.options.find(option => option.code === country)?.currency).toBe(currency);
    }
    expect(countryCurrencyLabel("fr")).toBe("Pays / devise");
    expect(regionMenuLabel("americas", "fr")).toBe("Amériques");
    expect(regionMenuLabel("europe", "fr")).toBe("Europe");
    expect(regionMenuLabel("europe", "tr")).toBe("Avrupa");
    expect(regionMenuLabel("europe", "ar-EG")).toBe("أوروبا");
  });
});
