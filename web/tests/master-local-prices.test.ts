import { describe, expect, it } from "vitest";
import { billingCountry, countryForLocale, formatLocalPrice, MASTER_PLAN_CODES, parseCountryQuote } from "../src/lib/master-local-prices";
import { SUPPORTED_COUNTRIES } from "../src/lib/worldwide-location";
import { CANONICAL_LOCALES } from "../src/lib/i18n/canonical-locales.generated";

describe("Country-specific Master quote policy", () => {
  it("maps all country options and language defaults independently", () => {
    for (const country of SUPPORTED_COUNTRIES) expect(billingCountry(country.code)).toEqual(country);
    for (const locale of CANONICAL_LOCALES) expect(countryForLocale(locale.code)?.currency).toBe(locale.currency);
    expect(countryForLocale("en-US")?.code).toBe("US");
    expect(countryForLocale("fr-FR")?.currency).toBe("EUR");
    expect(billingCountry("NZ")?.currency).toBe("NZD");
    expect(billingCountry("XX")).toBeUndefined();
  });
  const us = billingCountry("US")!;
  const rows = MASTER_PLAN_CODES.map(code => ({
    code, billing_country: "US", currency: "USD", local_price_available: true,
    monthly_price: 50, annual_price: 500, monthly_price_cad: 69.99,
  }));
  it("requires all six real quote amounts and rejects unsupported or contradictory quotes", () => {
    expect(parseCountryQuote(rows, us)?.plans.base.monthly).toBe(50);
    expect(parseCountryQuote(rows.slice(0, 2), us)).toBeNull();
    expect(parseCountryQuote([...rows, rows[0]], us)).toBeNull();
    for (const change of [{ currency: "CAD" }, { billing_country: "CA" }, { local_price_available: false }, { monthly_price: null }, { annual_price: NaN }, { annual_price: -1 }]) {
      expect(parseCountryQuote([{ ...rows[0], ...change }, ...rows.slice(1)], us)).toBeNull();
    }
  });
  it("uses the locale's number conventions and the actual quote currency, including zero-decimal currencies", () => {
    expect(formatLocalPrice(50, "USD", "en")).toContain("USD");
    expect(formatLocalPrice(50, "EUR", "fr-FR")).toContain("EUR");
    expect(formatLocalPrice(5000, "JPY", "ja")).not.toMatch(/\.00/);
  });
});
