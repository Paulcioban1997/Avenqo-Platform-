import { describe, expect, it } from "vitest";
import { countryCode, countryOptions, SUPPORTED_COUNTRIES, timezoneOptions, WORLD_TIMEZONES } from "../src/lib/worldwide-location";

describe("Worldwide onboarding locations", () => {
  it("offers exactly 49 unique countries, independently of language", () => {
    expect(SUPPORTED_COUNTRIES).toHaveLength(49);
    expect(new Set(SUPPORTED_COUNTRIES.map(c => c.code)).size).toBe(49);
    for (const locale of ["fr", "en", "ja", "ar", "ro"]) {
      expect(countryOptions(locale, "Canada")).toHaveLength(49);
    }
    expect(countryOptions("fr", "Canada").find(c => c.code === "NZ")?.label).toBe("Nouvelle-Zélande");
    expect(countryCode("États-Unis")).toBe("US");
    expect(countryCode("Myanmar")).toBe("MM");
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
