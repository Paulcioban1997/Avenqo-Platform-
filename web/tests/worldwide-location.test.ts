import { describe, expect, it } from "vitest";
import { countryCode, countryOptions, SUPPORTED_COUNTRIES, timezoneOptions, WORLD_TIMEZONES } from "../src/lib/worldwide-location";

describe("Worldwide onboarding locations", () => {
  it("offers exactly 249 unique countries, independently of language", () => {
    expect(SUPPORTED_COUNTRIES).toHaveLength(249);
    expect(new Set(SUPPORTED_COUNTRIES.map(c => c.code)).size).toBe(249);
    for (const locale of ["fr", "en", "ja", "ar", "ro"]) {
      expect(countryOptions(locale, "Canada")).toHaveLength(249);
    }
    expect(countryOptions("fr", "Canada").find(c => c.code === "NZ")?.label).toBe("Nouvelle-Zélande");
    expect(countryOptions("ro", "").every(c => /^[A-Z]{3}$/.test(c.currency || ""))).toBe(true);
    expect(countryOptions("ro", "").find(c => c.code === "RO")?.currency).toBe("RON");
    expect(countryOptions("tr", "").find(c => c.code === "US")?.currency).toBe("USD");
    expect(countryOptions("en", "").find(c => c.code === "AQ")?.currency).toBe("XXX");
    expect(countryCode("États-Unis")).toBe("US");
    expect(countryCode("Myanmar")).toBe("MM");
    expect(countryCode("United Arab Emirates")).toBe("AE");
    expect(countryCode("Antarctica")).toBe("AQ");
    expect(countryOptions("en", "International")[0].value).toBe("International");
  });
  it("includes global and non-integer IANA zones and preserves old identifiers", () => {
    expect(new Set(WORLD_TIMEZONES).size).toBe(WORLD_TIMEZONES.length);
    for (const zone of ["America/Montreal", "America/Vancouver", "Europe/Bucharest", "Asia/Kathmandu", "Australia/Eucla", "Pacific/Auckland", "Pacific/Chatham", "Pacific/Kiritimati", "Pacific/Pago_Pago", "UTC"]) {
      expect(timezoneOptions("UTC")).toContain(zone);
      expect(() => new Intl.DateTimeFormat("en", { timeZone: zone })).not.toThrow();
    }
    expect(timezoneOptions("Legacy/Example")[0]).toBe("Legacy/Example");
  });
});
